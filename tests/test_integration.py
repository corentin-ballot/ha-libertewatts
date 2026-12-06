"""End-to-end tests for LibertéWatts with a mocked API."""

from __future__ import annotations

from datetime import timedelta

from homeassistant import config_entries
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.libertewatts.const import (
    API_BASE,
    CONF_ACCEPT_HOURS,
    CONF_MIN_LEAD_MINUTES,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    auth_issue_id,
)

from .conftest import (
    BOOTSTRAP,
    BOOTSTRAP_URL,
    CHALLENGES_URL,
    REFRESH_URL,
    SIGN_IN_URL,
    make_challenges,
)


def _entry(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="uid-1",
        title="someone@example.com",
        data={CONF_EMAIL: "someone@example.com", CONF_REFRESH_TOKEN: "rt-0"},
        options=options,
    )
    entry.add_to_hass(hass)
    return entry


def _eid(hass: HomeAssistant, domain: str, key: str) -> str:
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"uid-1_{key}")


async def test_user_flow(hass: HomeAssistant, lw_api: AiohttpClientMocker) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: "someone@example.com", CONF_PASSWORD: "pw"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_EMAIL: "someone@example.com", CONF_REFRESH_TOKEN: "rt-new"}
    assert result["result"].unique_id == "uid-1"
    await hass.async_block_till_done()


async def test_user_flow_invalid_auth(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(SIGN_IN_URL, status=400, json={"error": {"message": "INVALID_LOGIN_CREDENTIALS"}})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: "someone@example.com", CONF_PASSWORD: "bad"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_entities(hass: HomeAssistant, lw_api: AiohttpClientMocker) -> None:
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    # rotated refresh token is persisted
    assert entry.data[CONF_REFRESH_TOKEN] == "rt-1"

    points = hass.states.get(_eid(hass, "sensor", "points"))
    assert points.state == "1707"
    assert points.attributes["euros"] == 0.34
    assert points.attributes["unit_of_measurement"] == "WattE"
    assert hass.states.get(_eid(hass, "sensor", "challenges_joined")).state == "14"
    assert hass.states.get(_eid(hass, "sensor", "challenges_validated")).state == "6"
    assert hass.states.get(_eid(hass, "sensor", "success_rate")).state == "100.0"
    assert hass.states.get(_eid(hass, "sensor", "streak")).state == "6"
    assert hass.states.get(_eid(hass, "sensor", "pending_challenges")).state == "2"
    assert hass.states.get(_eid(hass, "binary_sensor", "challenge_running")).state == "on"
    nxt = hass.states.get(_eid(hass, "sensor", "next_challenge"))
    assert nxt.attributes["id"] == "1"  # running, not ended: still the "next" one
    assert hass.states.get(_eid(hass, "sensor", "next_joined_challenge")).attributes["id"] == "1"
    assert hass.states.get(_eid(hass, "switch", "auto_accept")).state == "off"
    # password never stored
    assert CONF_PASSWORD not in entry.data


async def test_auto_accept_respects_lead_time(hass: HomeAssistant, lw_api: AiohttpClientMocker) -> None:
    entry = _entry(hass, **{CONF_MIN_LEAD_MINUTES: 35, CONF_ACCEPT_HOURS: []})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    events = []
    hass.bus.async_listen(f"{DOMAIN}_challenge_accepted", events.append)

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": _eid(hass, "switch", "auto_accept")}, blocking=True
    )
    await hass.async_block_till_done()

    # challenge 2 (in 3 h) joined; 3 (in 10 min) too late; 1 and 4 already joined
    assert _patched(lw_api) == ["/erasures/add/currentUser/2"]
    assert [e.data["id"] for e in events] == ["2"]


async def test_auth_failure_creates_repair_and_fix_flow_signs_in(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(REFRESH_URL, status=400, json={"error": {"message": "TOKEN_EXPIRED"}})
    assert await async_setup_component(hass, "repairs", {})
    entry = _entry(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR

    issue = ir.async_get(hass).async_get_issue(DOMAIN, auth_issue_id(entry.entry_id))
    assert issue is not None and issue.is_fixable
    assert any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())

    # API healthy again; fix the issue from the Repairs panel
    aioclient_mock.clear_requests()
    aioclient_mock.post(SIGN_IN_URL, json={"localId": "uid-1", "email": "someone@example.com", "refreshToken": "rt-fixed"})
    aioclient_mock.post(REFRESH_URL, json={"id_token": "id-2", "expires_in": "3600"})
    aioclient_mock.get(CHALLENGES_URL, json={"content": make_challenges()})
    aioclient_mock.get(BOOTSTRAP_URL, json=BOOTSTRAP)

    flow_manager = repairs_flow_manager(hass)
    issue_id = auth_issue_id(entry.entry_id)
    # HA < 2026.x reads issue_id from data, newer versions from context: pass both
    result = await flow_manager.async_init(
        DOMAIN, context={"issue_id": issue_id}, data={"issue_id": issue_id}
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "confirm"

    result = await flow_manager.async_configure(
        result["flow_id"], {CONF_EMAIL: "someone@example.com", CONF_PASSWORD: "pw"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.data[CONF_REFRESH_TOKEN] == "rt-fixed"
    assert entry.state is ConfigEntryState.LOADED
    assert ir.async_get(hass).async_get_issue(DOMAIN, auth_issue_id(entry.entry_id)) is None
    assert not any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())


async def test_reauth_flow(hass: HomeAssistant, lw_api: AiohttpClientMocker) -> None:
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: "someone@example.com", CONF_PASSWORD: "pw"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


def _patched(mock: AiohttpClientMocker) -> list[str]:
    return [str(c[1]).removeprefix(API_BASE) for c in mock.mock_calls if c[0] == "PATCH"]


async def test_calendar_lists_challenges(hass: HomeAssistant, lw_api: AiohttpClientMocker) -> None:
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    cal = _eid(hass, "calendar", "challenges")
    assert hass.states.get(cal).state == "on"  # challenge 1 is running
    resp = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": cal, "duration": {"days": 3}, "start_date_time": dt_util.now() - timedelta(hours=1)},
        blocking=True, return_response=True,
    )
    summaries = [e["summary"] for e in resp[cal]["events"]]
    assert summaries == ["✅ Challenge 1", "🔔 Challenge 3", "🔔 Challenge 2", "✅ Challenge 4"]


async def test_calendar_delete_leaves_and_autoaccept_respects_it(
    hass: HomeAssistant, lw_api: AiohttpClientMocker, hass_ws_client
) -> None:
    entry = _entry(hass, **{CONF_MIN_LEAD_MINUTES: 35, CONF_ACCEPT_HOURS: []})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    cal = _eid(hass, "calendar", "challenges")
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": "calendar/event/delete", "entity_id": cal, "uid": "4"})
    assert (await client.receive_json())["success"]
    # deleting a challenge you have not joined is refused
    await client.send_json_auto_id({"type": "calendar/event/delete", "entity_id": cal, "uid": "2"})
    assert not (await client.receive_json())["success"]

    assert _patched(lw_api) == ["/erasures/remove/currentUser/4"]
    coordinator = entry.runtime_data
    assert coordinator.find("4")["isUserErasure"] is False
    assert coordinator.declined == {"4"}

    # auto-accept joins 2 but not the challenge left by hand
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": _eid(hass, "switch", "auto_accept")}, blocking=True
    )
    await hass.async_block_till_done()
    assert _patched(lw_api) == ["/erasures/remove/currentUser/4", "/erasures/add/currentUser/2"]


async def test_todo_tick_joins_untick_leaves(hass: HomeAssistant, lw_api: AiohttpClientMocker) -> None:
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    todo = _eid(hass, "todo", "upcoming_challenges")
    assert hass.states.get(todo).state == "2"  # 2 and 3 not joined; 1 running is not listed

    items = await hass.services.async_call(
        "todo", "get_items", {"entity_id": todo}, blocking=True, return_response=True
    )
    assert [i["uid"] for i in items[todo]["items"]] == ["3", "2", "4"]

    await hass.services.async_call(
        "todo", "update_item", {"entity_id": todo, "item": "2", "status": "completed"}, blocking=True
    )
    await hass.services.async_call(
        "todo", "update_item", {"entity_id": todo, "item": "4", "status": "needs_action"}, blocking=True
    )
    assert _patched(lw_api) == ["/erasures/add/currentUser/2", "/erasures/remove/currentUser/4"]
    assert hass.states.get(todo).state == "2"  # 3 and 4 now
    # re-joining by hand clears the "declined" mark
    await hass.services.async_call(
        "todo", "update_item", {"entity_id": todo, "item": "4", "status": "completed"}, blocking=True
    )
    assert entry.runtime_data.declined == set()
