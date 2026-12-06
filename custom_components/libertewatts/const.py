"""Constants for the LibertéWatts integration."""

from __future__ import annotations

DOMAIN = "libertewatts"

API_BASE = "https://lw01.api.libertewatts.fr/lw-01"
# Public Firebase Web API key shipped inside the official mobile app.
FIREBASE_API_KEY = "AIzaSyDlol3NNp6FlUgE7WO_-7qy8kVZ8z3wDZM"

# Challenge times are returned as naive local times in France.
API_TIME_ZONE = "Europe/Paris"

CONF_REFRESH_TOKEN = "refresh_token"
CONF_ACCEPT_HOURS = "accept_hours"
CONF_MIN_LEAD_MINUTES = "min_lead_minutes"
CONF_SCAN_INTERVAL_MINUTES = "scan_interval_minutes"

DEFAULT_ACCEPT_HOURS: list[str] = []  # empty = any start hour
DEFAULT_MIN_LEAD_MINUTES = 35  # registering > 30 min ahead gives full gains
DEFAULT_SCAN_INTERVAL_MINUTES = 30

EVENT_CHALLENGE_ACCEPTED = f"{DOMAIN}_challenge_accepted"

SERVICE_ACCEPT = "accept_challenge"
SERVICE_REMOVE = "remove_challenge"
ATTR_CHALLENGE_ID = "challenge_id"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"


def auth_issue_id(entry_id: str) -> str:
    """Return the repair issue id raised when the sign-in is no longer valid."""
    return f"auth_failed_{entry_id}"
