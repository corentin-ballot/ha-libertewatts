"""Sensors for LibertéWatts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LwConfigEntry
from .coordinator import LwCoordinator
from .entity import LwEntity

PARALLEL_UPDATES = 0


def _next(c: LwCoordinator) -> dict[str, Any] | None:
    up = c.upcoming()
    return up[0] if up else None


def _next_joined(c: LwCoordinator) -> dict[str, Any] | None:
    return next((e for e in c.upcoming() if e.get("isUserErasure")), None)


def _round(value: Any, ndigits: int) -> Any:
    return round(value, ndigits) if isinstance(value, (int, float)) else value


def _points_attrs(c: LwCoordinator) -> dict[str, Any]:
    wallet, stats = c.data.wallet, c.data.stats
    return {
        "euros": _round(wallet.get("euroCurrent"), 2),
        "weekly_points": wallet.get("weeklyEarnedWattE"),
        "kwh_saved": stats.get("kwhSaved"),
        "euros_saved": _round(stats.get("eurosSaved"), 2),
        "co2_saved_kg": _round(stats.get("co2SavedKg"), 3),
        "points_from_challenges": stats.get("wattsFromChallenges"),
        "points_from_bonus": stats.get("wattsFromBonus"),
        "points_from_referral": stats.get("wattsFromReferral"),
        "points_from_other": stats.get("wattsFromOther"),
        "first_activity": stats.get("firstActivityDate"),
    }


def _success_rate(c: LwCoordinator) -> float | None:
    rate = c.data.stats.get("successRate")
    return round(rate * 100, 1) if isinstance(rate, (int, float)) else None


@dataclass(frozen=True, kw_only=True)
class LwSensorDescription(SensorEntityDescription):
    """Sensor description with value/attribute getters."""

    value_fn: Callable[[LwCoordinator], Any]
    attrs_fn: Callable[[LwCoordinator], dict[str, Any]] | None = None


SENSORS: tuple[LwSensorDescription, ...] = (
    LwSensorDescription(
        key="next_challenge",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda c: c.parse_ts((_next(c) or {}).get("start")),
        attrs_fn=lambda c: c.summarize(_next(c)),
    ),
    LwSensorDescription(
        key="next_joined_challenge",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda c: c.parse_ts((_next_joined(c) or {}).get("start")),
        attrs_fn=lambda c: c.summarize(_next_joined(c)),
    ),
    LwSensorDescription(
        key="pending_challenges",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: len(c.pending()),
        attrs_fn=lambda c: {"challenges": [c.summarize(e) for e in c.pending()]},
    ),
    LwSensorDescription(
        key="streak",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: c.data.streak.get("currentStreak"),
        attrs_fn=lambda c: {
            "record": c.data.streak.get("recordStreak"),
            "state": c.data.streak.get("state"),
            "last_results": c.data.streak.get("lastResults"),
            "community_share": _round(c.data.streak.get("communityShare"), 3),
        },
    ),
    LwSensorDescription(
        key="points",
        native_unit_of_measurement="WattE",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: c.data.wallet.get("wattECurrent", c.data.stats.get("wattsTotal")),
        attrs_fn=_points_attrs,
    ),
    LwSensorDescription(
        key="challenges_joined",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda c: c.data.stats.get("participatedChallenges"),
    ),
    LwSensorDescription(
        key="challenges_validated",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda c: c.data.stats.get("validatedChallenges"),
    ),
    LwSensorDescription(
        key="success_rate",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_success_rate,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LwConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(LwSensor(coordinator, d) for d in SENSORS)


class LwSensor(LwEntity, SensorEntity):
    """A LibertéWatts sensor."""

    entity_description: LwSensorDescription

    def __init__(self, coordinator: LwCoordinator, description: LwSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        return fn(self.coordinator) if fn else None
