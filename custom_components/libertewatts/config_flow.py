"""Config, re-authentication and options flows for LibertéWatts."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import LwAuthError, LwConnectionError, LwError, async_sign_in
from .const import (
    CONF_ACCEPT_HOURS,
    CONF_MIN_LEAD_MINUTES,
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL_MINUTES,
    DEFAULT_ACCEPT_HOURS,
    DEFAULT_MIN_LEAD_MINUTES,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DOMAIN,
    auth_issue_id,
)

_LOGGER = logging.getLogger(__name__)

CREDENTIALS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
        ),
    }
)


async def async_validate_credentials(
    hass: HomeAssistant, email: str, password: str
) -> tuple[dict[str, str] | None, dict[str, str]]:
    """Sign in. Return (result, errors) — shared by the config and repair flows."""
    try:
        result = await async_sign_in(async_get_clientsession(hass), email.strip(), password)
    except LwAuthError:
        return None, {"base": "invalid_auth"}
    except LwConnectionError:
        return None, {"base": "cannot_connect"}
    except LwError:
        _LOGGER.exception("Unexpected sign-in error")
        return None, {"base": "unknown"}
    return result, {}


class LwConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the sign-in."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            result, errors = await async_validate_credentials(
                self.hass, user_input[CONF_EMAIL], user_input[CONF_PASSWORD]
            )
            if result:
                await self.async_set_unique_id(result["uid"])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=result["email"],
                    data={CONF_EMAIL: result["email"], CONF_REFRESH_TOKEN: result["refresh_token"]},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                CREDENTIALS_SCHEMA, {CONF_EMAIL: (user_input or {}).get(CONF_EMAIL)}
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            result, errors = await async_validate_credentials(
                self.hass, user_input[CONF_EMAIL], user_input[CONF_PASSWORD]
            )
            if result:
                await self.async_set_unique_id(result["uid"])
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                ir.async_delete_issue(self.hass, DOMAIN, auth_issue_id(entry.entry_id))
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_EMAIL: result["email"],
                        CONF_REFRESH_TOKEN: result["refresh_token"],
                    },
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                CREDENTIALS_SCHEMA, {CONF_EMAIL: entry.data.get(CONF_EMAIL)}
            ),
            description_placeholders={"account": entry.title},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> LwOptionsFlow:
        return LwOptionsFlow()


class LwOptionsFlow(OptionsFlowWithReload):
    """Auto-accept rules and poll period."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        schema = vol.Schema(
            {
                vol.Optional(CONF_ACCEPT_HOURS): SelectSelector(
                    SelectSelectorConfig(
                        options=[str(h) for h in range(24)],
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key=CONF_ACCEPT_HOURS,
                    )
                ),
                vol.Required(CONF_MIN_LEAD_MINUTES): NumberSelector(
                    NumberSelectorConfig(
                        min=0, max=720, step=5, mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
                vol.Required(CONF_SCAN_INTERVAL_MINUTES): NumberSelector(
                    NumberSelectorConfig(
                        min=5, max=180, step=5, mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
            }
        )
        current = {
            CONF_ACCEPT_HOURS: DEFAULT_ACCEPT_HOURS,
            CONF_MIN_LEAD_MINUTES: DEFAULT_MIN_LEAD_MINUTES,
            CONF_SCAN_INTERVAL_MINUTES: DEFAULT_SCAN_INTERVAL_MINUTES,
            **self.config_entry.options,
        }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, current),
        )
