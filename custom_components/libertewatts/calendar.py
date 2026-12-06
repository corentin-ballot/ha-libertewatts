"""Calendar of LibertéWatts challenges. Deleting a joined event leaves it."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEntityFeature,
    CalendarEvent,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import LwConfigEntry
from . import formatting as fmt
from .api import LwError
from .const import DOMAIN
from .coordinator import LwCoordinator
from .entity import LwEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LwConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the calendar."""
    async_add_entities([LwChallengeCalendar(entry.runtime_data)])


class LwChallengeCalendar(LwEntity, CalendarEntity):
    """All listed challenges: joined, to accept, won, missed."""

    _attr_supported_features = CalendarEntityFeature.DELETE_EVENT

    def __init__(self, coordinator: LwCoordinator) -> None:
        super().__init__(coordinator, "challenges")

    def _events(self) -> list[CalendarEvent]:
        c = self.coordinator
        lang = self.hass.config.language if self.hass else None
        events = []
        for ch in c.data.challenges if c.data else []:
            start, end = c.parse_ts(ch.get("start")), c.parse_ts(ch.get("end"))
            if not start or not end:
                continue
            events.append(
                CalendarEvent(
                    start=start,
                    end=end,
                    summary=f"{fmt.icon(ch)} {fmt.title(ch)}",
                    description=fmt.description(ch, lang, leave_hint=c.is_open(ch)),
                    uid=str(ch.get("idErasure")),
                )
            )
        return sorted(events, key=lambda e: e.start)

    @property
    def event(self) -> CalendarEvent | None:
        """The running or next challenge."""
        now = dt_util.now()
        return next((e for e in self._events() if e.end > now), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [e for e in self._events() if e.end > start_date and e.start < end_date]

    async def async_delete_event(
        self,
        uid: str,
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        """Leave the challenge (only a joined one that has not started)."""
        challenge = self.coordinator.find(uid)
        if challenge is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_found")
        if not self.coordinator.is_open(challenge):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_open")
        if not challenge.get("isUserErasure"):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_joined")
        try:
            ok = await self.coordinator.async_remove(uid)
        except LwError as err:
            raise HomeAssistantError(str(err)) from err
        if not ok:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="remove_failed")
