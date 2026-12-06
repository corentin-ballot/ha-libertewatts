"""'Challenge running' binary sensor, re-evaluated every minute."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from . import LwConfigEntry
from .coordinator import LwCoordinator
from .entity import LwEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LwConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensor."""
    async_add_entities([LwChallengeRunning(entry.runtime_data)])


class LwChallengeRunning(LwEntity, BinarySensorEntity):
    """On while a joined challenge is in progress (local clock, no API call)."""

    def __init__(self, coordinator: LwCoordinator) -> None:
        super().__init__(coordinator, "challenge_running")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_interval(self.hass, self._tick, timedelta(minutes=1))
        )

    @callback
    def _tick(self, _now: datetime) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        # Purely time-based once challenges are known: stays valid during API outages.
        return self.coordinator.data is not None

    @property
    def is_on(self) -> bool:
        return self.coordinator.active() is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.coordinator.summarize(self.coordinator.active())
