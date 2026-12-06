"""The LibertéWatts integration (unofficial)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .api import LwApi
from .const import API_TIME_ZONE, CONF_REFRESH_TOKEN, DOMAIN, auth_issue_id
from .coordinator import LwCoordinator
from .services import async_setup_services

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TODO,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type LwConfigEntry = ConfigEntry[LwCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration services."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LwConfigEntry) -> bool:
    """Set up LibertéWatts from a config entry."""

    @callback
    def _token_updated(new_token: str) -> None:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_REFRESH_TOKEN: new_token}
        )

    api = LwApi(async_get_clientsession(hass), entry.data[CONF_REFRESH_TOKEN], _token_updated)
    tz = await dt_util.async_get_time_zone(API_TIME_ZONE)
    coordinator = LwCoordinator(hass, entry, api, tz or dt_util.get_default_time_zone())
    await coordinator.async_load_declined()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LwConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: LwConfigEntry) -> None:
    """Drop the pending repair and stored data when the entry is deleted."""
    ir.async_delete_issue(hass, DOMAIN, auth_issue_id(entry.entry_id))
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.declined").async_remove()
