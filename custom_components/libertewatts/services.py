"""Services: join or leave a challenge by id."""

from __future__ import annotations

from typing import TYPE_CHECKING

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import LwError
from .const import (
    ATTR_CHALLENGE_ID,
    ATTR_CONFIG_ENTRY_ID,
    DOMAIN,
    SERVICE_ACCEPT,
    SERVICE_REMOVE,
)

if TYPE_CHECKING:
    from .coordinator import LwCoordinator

SERVICE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CHALLENGE_ID): vol.All(vol.Coerce(str), cv.string),
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
    }
)


def _coordinator(hass: HomeAssistant, call: ServiceCall) -> LwCoordinator:
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
        and (ATTR_CONFIG_ENTRY_ID not in call.data or e.entry_id == call.data[ATTR_CONFIG_ENTRY_ID])
    ]
    if len(entries) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_entry" if not entries else "several_entries",
        )
    return entries[0].runtime_data


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the services."""

    async def _accept(call: ServiceCall) -> None:
        coordinator = _coordinator(hass, call)
        try:
            ok = await coordinator.async_accept(call.data[ATTR_CHALLENGE_ID])
        except LwError as err:
            raise HomeAssistantError(str(err)) from err
        await coordinator.async_request_refresh()
        if not ok:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="accept_failed"
            )

    async def _remove(call: ServiceCall) -> None:
        coordinator = _coordinator(hass, call)
        try:
            ok = await coordinator.async_remove(call.data[ATTR_CHALLENGE_ID])
        except LwError as err:
            raise HomeAssistantError(str(err)) from err
        await coordinator.async_request_refresh()
        if not ok:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="remove_failed"
            )

    hass.services.async_register(DOMAIN, SERVICE_ACCEPT, _accept, schema=SERVICE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_REMOVE, _remove, schema=SERVICE_SCHEMA)
