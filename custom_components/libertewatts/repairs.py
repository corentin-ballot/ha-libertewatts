"""Repair flow: sign in again straight from Settings > Repairs."""

from __future__ import annotations

from typing import Any

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .config_flow import CREDENTIALS_SCHEMA, async_validate_credentials
from .const import CONF_REFRESH_TOKEN, DOMAIN


class AuthRepairFlow(RepairsFlow):
    """Ask for the password, store the new session and reload the entry."""

    def __init__(self, entry_id: str) -> None:
        self._entry_id = entry_id

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> data_entry_flow.FlowResult:
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None:  # entry deleted meanwhile: nothing left to fix
            return self.async_create_entry(data={})
        errors: dict[str, str] = {}
        if user_input is not None:
            result, errors = await async_validate_credentials(
                self.hass, user_input[CONF_EMAIL], user_input[CONF_PASSWORD]
            )
            if result and result["uid"] != entry.unique_id:
                errors = {"base": "wrong_account"}
            elif result:
                # The coordinator also started HA's own re-auth flow: close it.
                flows = self.hass.config_entries.flow
                for flow in flows.async_progress_by_handler(
                    DOMAIN, match_context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id}
                ):
                    flows.async_abort(flow["flow_id"])
                self.hass.config_entries.async_update_entry(
                    entry,
                    data={
                        **entry.data,
                        CONF_EMAIL: result["email"],
                        CONF_REFRESH_TOKEN: result["refresh_token"],
                    },
                )
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="confirm",
            data_schema=self.add_suggested_values_to_schema(
                CREDENTIALS_SCHEMA, {CONF_EMAIL: entry.data.get(CONF_EMAIL)}
            ),
            description_placeholders={"account": entry.title},
            errors=errors,
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """Create the fix flow for an auth_failed issue."""
    return AuthRepairFlow(str((data or {}).get("entry_id", "")))
