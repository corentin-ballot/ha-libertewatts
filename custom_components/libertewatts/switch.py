"""Auto-accept switch."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import LwConfigEntry
from .coordinator import LwCoordinator
from .entity import LwEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LwConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switch."""
    async_add_entities([LwAutoAcceptSwitch(entry.runtime_data)])


class LwAutoAcceptSwitch(LwEntity, SwitchEntity, RestoreEntity):
    """Join eligible challenges automatically (rules in the integration options)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: LwCoordinator) -> None:
        super().__init__(coordinator, "auto_accept")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state == STATE_ON:
            self.coordinator.auto_accept = True
            await self.coordinator.async_request_refresh()

    @property
    def available(self) -> bool:
        return True  # a setting, usable even while the API is down

    @property
    def is_on(self) -> bool:
        return self.coordinator.auto_accept

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.auto_accept = True
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.auto_accept = False
        self.async_write_ha_state()
