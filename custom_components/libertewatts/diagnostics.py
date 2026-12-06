"""Diagnostics: challenges and stats only, no personal data."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import LwConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LwConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "options": dict(entry.options),
        "auto_accept": coordinator.auto_accept,
        "last_update_success": coordinator.last_update_success,
        "challenges": data.challenges if data else None,
        "wallet": data.wallet if data else None,
        "wallet_stats": data.stats if data else None,
        "streak": data.streak if data else None,
        "bootstrap_keys": sorted(data.bootstrap) if data else None,
    }
