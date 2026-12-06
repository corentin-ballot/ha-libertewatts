"""Fixtures for LibertéWatts tests."""

from __future__ import annotations

from datetime import timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.libertewatts.const import API_BASE, FIREBASE_API_KEY

SIGN_IN_URL = (
    "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
    f"?key={FIREBASE_API_KEY}"
)
REFRESH_URL = f"https://securetoken.googleapis.com/v1/token?key={FIREBASE_API_KEY}"
CHALLENGES_URL = f"{API_BASE}/erasures/paginated?page=0&size=20"
BOOTSTRAP_URL = f"{API_BASE}/bootstrap?includeUpcoming=true"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow loading custom_components/ in every test."""
    return


def _naive_paris(delta: timedelta) -> str:
    paris = dt_util.get_time_zone("Europe/Paris")
    return (dt_util.now(paris) + delta).replace(tzinfo=None, microsecond=0).isoformat()


def make_challenges() -> list[dict]:
    """Joined & running now, open in 3 h, open in 10 min, joined in 2 days."""

    def ch(cid, start, end, joined):
        return {
            "idErasure": cid,
            "stateErasure": "AVAILABLE",
            "start": _naive_paris(start),
            "end": _naive_paris(end),
            "title": f"Challenge {cid}",
            "titleType": "Pic de conso",
            "gains": 60,
            "isUserErasure": joined,
            "numberParticipants": 100,
        }

    return [
        ch("4", timedelta(days=2), timedelta(days=2, hours=1), True),
        ch("3", timedelta(minutes=10), timedelta(minutes=70), False),
        ch("2", timedelta(hours=3), timedelta(hours=4), False),
        ch("1", timedelta(minutes=-10), timedelta(minutes=50), True),
    ]


BOOTSTRAP = {
    "me": {"email": "someone@example.com", "wallet": {"wattECurrent": 1707, "euroCurrent": 0.3415, "weeklyEarnedWattE": 857}},
    "walletStats": {
        "participatedChallenges": 14,
        "validatedChallenges": 6,
        "successRate": 1.0,
        "kwhSaved": 8.885,
        "wattsFromChallenges": 490,
    },
    "streak": {"state": "IN_PROGRESS", "currentStreak": 6, "recordStreak": 6, "lastResults": ["SUCCESS"]},
}


@pytest.fixture
def lw_api(aioclient_mock):
    """Healthy API."""
    aioclient_mock.post(
        SIGN_IN_URL,
        json={"localId": "uid-1", "email": "someone@example.com", "refreshToken": "rt-new"},
    )
    aioclient_mock.post(
        REFRESH_URL, json={"id_token": "id-1", "expires_in": "3600", "refresh_token": "rt-1"}
    )
    aioclient_mock.get(CHALLENGES_URL, json={"content": make_challenges()})
    aioclient_mock.get(BOOTSTRAP_URL, json=BOOTSTRAP)
    for cid in ("2", "3", "4"):
        aioclient_mock.patch(f"{API_BASE}/erasures/add/currentUser/{cid}", text="")
        aioclient_mock.patch(f"{API_BASE}/erasures/remove/currentUser/{cid}", text="")
    return aioclient_mock
