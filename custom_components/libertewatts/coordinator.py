"""Data update coordinator for LibertéWatts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo
import json
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import LwApi, LwAuthError, LwError
from .const import (
    CONF_ACCEPT_HOURS,
    CONF_MIN_LEAD_MINUTES,
    CONF_SCAN_INTERVAL_MINUTES,
    DEFAULT_ACCEPT_HOURS,
    DEFAULT_MIN_LEAD_MINUTES,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DOMAIN,
    EVENT_CHALLENGE_ACCEPTED,
    auth_issue_id,
)

if TYPE_CHECKING:
    from . import LwConfigEntry

_LOGGER = logging.getLogger(__name__)


@dataclass
class LwData:
    """What one poll returns."""

    challenges: list[dict[str, Any]] = field(default_factory=list)
    bootstrap: dict[str, Any] = field(default_factory=dict)

    @property
    def wallet(self) -> dict[str, Any]:
        return (self.bootstrap.get("me") or {}).get("wallet") or {}

    @property
    def stats(self) -> dict[str, Any]:
        return self.bootstrap.get("walletStats") or {}

    @property
    def streak(self) -> dict[str, Any]:
        return self.bootstrap.get("streak") or {}


class LwCoordinator(DataUpdateCoordinator[LwData]):
    """Poll the API, auto-accept challenges, raise a repair when signed out."""

    config_entry: LwConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: LwConfigEntry, api: LwApi, tz: tzinfo
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                minutes=entry.options.get(
                    CONF_SCAN_INTERVAL_MINUTES, DEFAULT_SCAN_INTERVAL_MINUTES
                )
            ),
        )
        self.api = api
        self.tz = tz
        self.auto_accept = False  # driven by the switch entity
        # Challenges the user left by hand: auto-accept must not join them again.
        self.declined: set[str] = set()
        self._store: Store[list[str]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.declined")

    async def async_load_declined(self) -> None:
        self.declined = set(await self._store.async_load() or [])

    def _save_declined(self) -> None:
        self._store.async_delay_save(lambda: sorted(self.declined), 1)

    # ---- helpers ----------------------------------------------------------
    def parse_ts(self, value: str | None) -> datetime | None:
        if not value:
            return None
        parsed = dt_util.parse_datetime(value)
        if parsed is None:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=self.tz)

    def summarize(self, challenge: dict[str, Any] | None) -> dict[str, Any]:
        if not challenge:
            return {}
        start = self.parse_ts(challenge.get("start"))
        end = self.parse_ts(challenge.get("end"))
        return {
            "id": challenge.get("idErasure"),
            "title": challenge.get("title"),
            "type": challenge.get("titleType"),
            "description": challenge.get("description"),
            "start": start.isoformat() if start else None,
            "end": end.isoformat() if end else None,
            "gains": challenge.get("gains"),
            "state": challenge.get("stateErasure"),
            "registered": bool(challenge.get("isUserErasure")),
            "participants": challenge.get("numberParticipants"),
        }

    def upcoming(self) -> list[dict[str, Any]]:
        """Open challenges that have not ended yet, soonest first."""
        if not self.data:
            return []
        now = dt_util.now()
        items = [
            c
            for c in self.data.challenges
            if c.get("stateErasure") == "AVAILABLE"
            and (end := self.parse_ts(c.get("end"))) is not None
            and end > now
        ]
        return sorted(items, key=lambda c: self.parse_ts(c.get("start")) or now)

    def pending(self) -> list[dict[str, Any]]:
        """Upcoming challenges the user has not joined yet."""
        now = dt_util.now()
        return [
            c
            for c in self.upcoming()
            if not c.get("isUserErasure")
            and (start := self.parse_ts(c.get("start"))) is not None
            and start > now
        ]

    def active(self) -> dict[str, Any] | None:
        """Joined challenge running right now, if any."""
        if not self.data:
            return None
        now = dt_util.now()
        for c in self.data.challenges:
            start, end = self.parse_ts(c.get("start")), self.parse_ts(c.get("end"))
            if c.get("isUserErasure") and start and end and start <= now < end:
                return c
        return None

    def is_open(self, challenge: dict[str, Any]) -> bool:
        """Can still be joined or left (available and not started)."""
        start = self.parse_ts(challenge.get("start"))
        return (
            challenge.get("stateErasure") == "AVAILABLE"
            and start is not None
            and start > dt_util.now()
        )

    def find(self, challenge_id: str) -> dict[str, Any] | None:
        if not self.data:
            return None
        return next(
            (c for c in self.data.challenges if str(c.get("idErasure")) == challenge_id),
            None,
        )

    # ---- polling ----------------------------------------------------------
    async def _async_update_data(self) -> LwData:
        try:
            challenges = await self.api.async_get_challenges()
            try:
                bootstrap = await self.api.async_get_bootstrap()
            except LwAuthError:
                raise
            except LwError as err:  # keep challenges working if this one fails
                _LOGGER.warning("Could not read wallet/stats: %s", err)
                bootstrap = self.data.bootstrap if self.data else {}
        except LwAuthError as err:
            self._raise_auth_issue()
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except LwError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        ir.async_delete_issue(self.hass, DOMAIN, auth_issue_id(self.config_entry.entry_id))
        known = {str(c.get("idErasure")) for c in challenges}
        if self.declined - known:  # forget challenges no longer listed
            self.declined &= known
            self._save_declined()
        data = LwData(challenges=challenges, bootstrap=bootstrap)
        if self.auto_accept:
            await self._auto_accept(data)
        return data

    def _raise_auth_issue(self) -> None:
        entry = self.config_entry
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            auth_issue_id(entry.entry_id),
            is_fixable=True,
            is_persistent=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="auth_failed",
            translation_placeholders={"account": entry.title},
            data={"entry_id": entry.entry_id},
        )

    # ---- challenges -------------------------------------------------------
    def _eligible(self, challenge: dict[str, Any], now: datetime) -> bool:
        opts = self.config_entry.options
        hours = {int(h) for h in opts.get(CONF_ACCEPT_HOURS, DEFAULT_ACCEPT_HOURS)}
        lead = timedelta(minutes=opts.get(CONF_MIN_LEAD_MINUTES, DEFAULT_MIN_LEAD_MINUTES))
        start = self.parse_ts(challenge.get("start"))
        return (
            start is not None
            and challenge.get("stateErasure") == "AVAILABLE"
            and not challenge.get("isUserErasure")
            and str(challenge.get("idErasure")) not in self.declined
            and start - now >= lead
            and (not hours or start.astimezone(self.tz).hour in hours)
        )

    async def _auto_accept(self, data: LwData) -> None:
        now = dt_util.now()
        for challenge in data.challenges:
            if self._eligible(challenge, now):
                try:
                    await self.async_accept(challenge, manual=False)
                except LwAuthError:
                    raise
                except LwError as err:
                    _LOGGER.warning("Auto-accept of %s failed: %s", challenge.get("idErasure"), err)

    def _apply_response(self, challenge: dict[str, Any], text: str) -> None:
        """The API answers with the updated challenge: merge it in place."""
        try:
            updated = json.loads(text) if text else None
        except json.JSONDecodeError:
            return
        if isinstance(updated, dict) and str(updated.get("idErasure")) == str(
            challenge.get("idErasure")
        ):
            challenge.update(updated)

    async def async_accept(self, challenge: dict[str, Any] | str, manual: bool = True) -> bool:
        """Join a challenge. Fires an event on success."""
        if isinstance(challenge, str):
            challenge = self.find(challenge) or {"idErasure": challenge}
        cid = str(challenge.get("idErasure"))
        status, text = await self.api.async_register(cid)
        ok = 200 <= status < 300 or "already" in text.lower()
        if not ok:
            _LOGGER.warning("Joining challenge %s failed: %s %s", cid, status, text[:200])
            return False
        _LOGGER.info("Joined challenge %s (%s)", cid, challenge.get("start"))
        self._apply_response(challenge, text)
        challenge["isUserErasure"] = True
        if manual and cid in self.declined:
            self.declined.discard(cid)
            self._save_declined()
        self.hass.bus.async_fire(EVENT_CHALLENGE_ACCEPTED, self.summarize(challenge))
        if manual and self.data:
            self.async_update_listeners()
        return True

    async def async_remove(self, challenge_id: str) -> bool:
        """Leave a challenge; auto-accept will not join it again."""
        status, text = await self.api.async_unregister(challenge_id)
        ok = 200 <= status < 300
        if not ok:
            _LOGGER.warning("Leaving challenge %s failed: %s %s", challenge_id, status, text[:200])
            return False
        _LOGGER.info("Left challenge %s", challenge_id)
        if challenge := self.find(challenge_id):
            self._apply_response(challenge, text)
            challenge["isUserErasure"] = False
        self.declined.add(challenge_id)
        self._save_declined()
        if self.data:
            self.async_update_listeners()
        return True
