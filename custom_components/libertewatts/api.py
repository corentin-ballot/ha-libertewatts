"""Minimal async client for the (unofficial) LibertéWatts API.

Authentication is Firebase email/password. Only the Firebase refresh token is
kept; the password is never stored.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
import logging
import time
from typing import Any

import aiohttp

from .const import API_BASE, FIREBASE_API_KEY

_LOGGER = logging.getLogger(__name__)

_TIMEOUT = aiohttp.ClientTimeout(total=20)
_SIGN_IN_URL = (
    "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
    f"?key={FIREBASE_API_KEY}"
)
_REFRESH_URL = f"https://securetoken.googleapis.com/v1/token?key={FIREBASE_API_KEY}"

# Firebase error codes that mean "credentials or session no longer valid".
_AUTH_ERROR_CODES = {
    "EMAIL_NOT_FOUND",
    "INVALID_EMAIL",
    "INVALID_GRANT_TYPE",
    "INVALID_LOGIN_CREDENTIALS",
    "INVALID_PASSWORD",
    "INVALID_REFRESH_TOKEN",
    "MISSING_REFRESH_TOKEN",
    "TOKEN_EXPIRED",
    "USER_DISABLED",
    "USER_NOT_FOUND",
}


class LwError(Exception):
    """Generic API error."""


class LwConnectionError(LwError):
    """Network problem or timeout."""


class LwAuthError(LwError):
    """The credentials or the stored session are no longer valid."""


def _firebase_error_code(body: Any) -> str:
    try:
        message = body["error"]["message"]
    except (KeyError, TypeError):
        return "UNKNOWN"
    # e.g. "TOO_MANY_ATTEMPTS_TRY_LATER : Access to this account ..."
    return str(message).split(" ")[0].split(":")[0]


async def _post_firebase(
    session: aiohttp.ClientSession, url: str, **kwargs: Any
) -> dict[str, Any]:
    try:
        async with session.post(url, timeout=_TIMEOUT, **kwargs) as resp:
            body = await resp.json(content_type=None)
            status = resp.status
    except (aiohttp.ClientError, TimeoutError, json.JSONDecodeError) as err:
        raise LwConnectionError(f"Firebase request failed: {err!r}") from err
    if status != 200:
        code = _firebase_error_code(body)
        if code in _AUTH_ERROR_CODES:
            raise LwAuthError(code)
        raise LwError(f"Firebase error {status}: {code}")
    return body


async def async_sign_in(
    session: aiohttp.ClientSession, email: str, password: str
) -> dict[str, str]:
    """Sign in with email/password. Return uid, email and refresh token."""
    body = await _post_firebase(
        session,
        _SIGN_IN_URL,
        json={"email": email, "password": password, "returnSecureToken": True},
    )
    return {
        "uid": body["localId"],
        "email": body.get("email") or email,
        "refresh_token": body["refreshToken"],
    }


class LwApi:
    """Authenticated API client."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        refresh_token: str,
        token_updated: Callable[[str], None] | None = None,
    ) -> None:
        self._session = session
        self._refresh_token = refresh_token
        self._token_updated = token_updated
        self._id_token: str | None = None
        self._expires = 0.0
        self._lock = asyncio.Lock()

    async def _ensure_id_token(self, force: bool = False) -> str:
        async with self._lock:
            if not force and self._id_token and time.monotonic() < self._expires:
                return self._id_token
            body = await _post_firebase(
                self._session,
                _REFRESH_URL,
                data={"grant_type": "refresh_token", "refresh_token": self._refresh_token},
            )
            self._id_token = body["id_token"]
            self._expires = time.monotonic() + int(body.get("expires_in", 3600)) - 300
            new_refresh = body.get("refresh_token")
            if new_refresh and new_refresh != self._refresh_token:
                self._refresh_token = new_refresh
                if self._token_updated:
                    self._token_updated(new_refresh)
            return self._id_token

    async def _request(
        self, method: str, path: str, *, retry_auth: bool = True
    ) -> tuple[int, str]:
        token = await self._ensure_id_token()
        try:
            async with self._session.request(
                method,
                API_BASE + path,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                data=b"" if method in ("POST", "PUT", "PATCH") else None,
                timeout=_TIMEOUT,
            ) as resp:
                status, text = resp.status, await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LwConnectionError(f"{method} {path} failed: {err!r}") from err
        if status == 401:
            if retry_auth:
                await self._ensure_id_token(force=True)
                return await self._request(method, path, retry_auth=False)
            raise LwAuthError("API refused a freshly refreshed token")
        return status, text

    async def _get_json(self, path: str) -> Any:
        status, text = await self._request("GET", path)
        if status != 200:
            raise LwError(f"GET {path} -> {status}: {text[:200]}")
        try:
            return json.loads(text) if text else None
        except json.JSONDecodeError as err:
            raise LwError(f"GET {path}: invalid JSON") from err

    async def _write(self, path: str, methods: tuple[str, ...]) -> tuple[int, str]:
        """Try verbs in order; 405 only means 'wrong verb'."""
        status, text = 405, ""
        for method in methods:
            status, text = await self._request(method, path)
            if status != 405:
                break
        return status, text

    async def async_get_challenges(self, size: int = 20) -> list[dict[str, Any]]:
        """Return the latest challenges ("erasures"), newest first."""
        data = await self._get_json(f"/erasures/paginated?page=0&size={size}")
        return (data or {}).get("content") or []

    async def async_get_bootstrap(self) -> dict[str, Any]:
        """Return the app home payload (wallet, stats, streak, ...)."""
        return await self._get_json("/bootstrap?includeUpcoming=true") or {}

    async def async_register(self, challenge_id: str) -> tuple[int, str]:
        """Register the current user to a challenge."""
        return await self._write(
            f"/erasures/add/currentUser/{challenge_id}", ("PATCH", "POST", "PUT")
        )

    async def async_unregister(self, challenge_id: str) -> tuple[int, str]:
        """Unregister the current user from a challenge."""
        return await self._write(
            f"/erasures/remove/currentUser/{challenge_id}", ("PATCH", "DELETE", "POST")
        )
