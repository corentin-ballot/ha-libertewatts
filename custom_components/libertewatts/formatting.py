"""Human-readable texts for calendar events and to-do items.

Calendar/to-do content cannot use Home Assistant's translation files, so the
few strings needed are kept here (French and English).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

_TEXT = {
    "fr": {
        "days": ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."],
        "points": "pts",
        "gains": "Gains",
        "participants": "Participants",
        "status": "Statut",
        "joined": "Inscrit",
        "to_accept": "À accepter",
        "SUCCESS": "Réussi",
        "FAILED": "Échoué",
        "MISSED": "Manqué (non inscrit)",
        "WAITING_VALIDATION": "En attente de validation",
        "leave_hint": "Supprimer cet événement = se désinscrire du défi.",
    },
    "en": {
        "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "points": "pts",
        "gains": "Gains",
        "participants": "Participants",
        "status": "Status",
        "joined": "Joined",
        "to_accept": "To accept",
        "SUCCESS": "Won",
        "FAILED": "Failed",
        "MISSED": "Missed (not joined)",
        "WAITING_VALIDATION": "Waiting for validation",
        "leave_hint": "Delete this event to leave the challenge.",
    },
}

_ICONS = {"SUCCESS": "🏆", "FAILED": "❌", "MISSED": "⏭️", "WAITING_VALIDATION": "⏳"}


def texts(language: str | None) -> dict[str, Any]:
    """Strings for the Home Assistant language (French or English)."""
    return _TEXT["fr" if (language or "").lower().startswith("fr") else "en"]


def status_key(challenge: dict[str, Any]) -> str:
    state = challenge.get("stateErasure") or ""
    if state == "AVAILABLE":
        return "joined" if challenge.get("isUserErasure") else "to_accept"
    return state


def icon(challenge: dict[str, Any]) -> str:
    state = challenge.get("stateErasure") or ""
    if state == "AVAILABLE":
        return "✅" if challenge.get("isUserErasure") else "🔔"
    return _ICONS.get(state, "•")


def title(challenge: dict[str, Any]) -> str:
    return str(challenge.get("title") or challenge.get("titleType") or "LibertéWatts").strip()


def description(
    challenge: dict[str, Any], language: str | None, leave_hint: bool = False
) -> str:
    t = texts(language)
    key = status_key(challenge)
    lines = []
    if challenge.get("description"):
        lines.append(str(challenge["description"]).strip())
    lines.append(f"{t['status']} : {t.get(key, key)}")
    if challenge.get("gains") is not None:
        lines.append(f"{t['gains']} : {challenge['gains']} {t['points']}")
    if challenge.get("numberParticipants"):
        lines.append(f"{t['participants']} : {challenge['numberParticipants']}")
    if leave_hint and challenge.get("isUserErasure"):
        lines.append(t["leave_hint"])
    lines.append(f"ID : {challenge.get('idErasure')}")
    return "\n".join(lines)


def slot(start: datetime, end: datetime | None, language: str | None) -> str:
    """e.g. 'lun. 07/12 08:00–09:00'."""
    day = texts(language)["days"][start.weekday()]
    out = f"{day} {start:%d/%m %H:%M}"
    return f"{out}–{end:%H:%M}" if end else out
