"""Upcoming challenges as a to-do list: tick to join, untick to leave."""

from __future__ import annotations

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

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
    """Set up the to-do list."""
    async_add_entities([LwChallengeTodo(entry.runtime_data)])


class LwChallengeTodo(LwEntity, TodoListEntity):
    """One item per challenge that can still be joined or left."""

    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self, coordinator: LwCoordinator) -> None:
        super().__init__(coordinator, "upcoming_challenges")

    @property
    def todo_items(self) -> list[TodoItem]:
        c = self.coordinator
        lang = self.hass.config.language if self.hass else None
        items = []
        for ch in c.upcoming():
            if not c.is_open(ch):
                continue
            start, end = c.parse_ts(ch.get("start")), c.parse_ts(ch.get("end"))
            gains = f" · {ch['gains']} pts" if ch.get("gains") is not None else ""
            items.append(
                TodoItem(
                    uid=str(ch.get("idErasure")),
                    summary=f"{fmt.slot(start, end, lang)} · {fmt.title(ch)}{gains}",
                    status=(
                        TodoItemStatus.COMPLETED
                        if ch.get("isUserErasure")
                        else TodoItemStatus.NEEDS_ACTION
                    ),
                    due=start,
                    description=fmt.description(ch, lang, True),
                )
            )
        return items

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Ticked = join, unticked = leave. Other edits are ignored."""
        challenge = self.coordinator.find(str(item.uid))
        if challenge is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_found")
        if not self.coordinator.is_open(challenge):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_open")
        joined = bool(challenge.get("isUserErasure"))
        try:
            if item.status == TodoItemStatus.COMPLETED and not joined:
                if not await self.coordinator.async_accept(challenge):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="accept_failed"
                    )
            elif item.status == TodoItemStatus.NEEDS_ACTION and joined:
                if not await self.coordinator.async_remove(str(item.uid)):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="remove_failed"
                    )
        except LwError as err:
            raise HomeAssistantError(str(err)) from err
        self.async_write_ha_state()
