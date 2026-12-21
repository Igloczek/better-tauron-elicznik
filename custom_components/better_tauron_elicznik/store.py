"""Persistent stores and pure login-throttle decisions for Better Tauron eLicznik."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from .const import (
    CONST_URL_SERVICE,
    DOMAIN,
    LOGIN_PROTECTIVE_BACKOFF,
    LOGIN_THROTTLE_LIMIT,
    LOGIN_THROTTLE_WINDOW,
    RATE_LIMIT_BACKOFF,
    RATE_LIMIT_BACKOFF_CAP,
    SESSION_COOKIE_NAMES,
)

STORAGE_VERSION = 1
MAX_STORED_COOKIES = 100
MAX_COOKIE_NAME_LENGTH = 128
MAX_COOKIE_VALUE_LENGTH = 4096
MAX_THROTTLE_ATTEMPTS = 64


def _bounded_cookies(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    cookies: dict[str, str] = {}
    for key, value in list(raw.items())[:MAX_STORED_COOKIES]:
        if (
            isinstance(key, str)
            and isinstance(value, str)
            and 0 < len(key) <= MAX_COOKIE_NAME_LENGTH
            and len(value) <= MAX_COOKIE_VALUE_LENGTH
        ):
            cookies[key] = value
    return cookies


def _session_cookies(raw: Any) -> dict[str, str]:
    return {
        key: value
        for key, value in _bounded_cookies(raw).items()
        if key.lower() in SESSION_COOKIE_NAMES
    }


def _parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def session_store_key(entry_id: str, service: str = CONST_URL_SERVICE) -> str:
    return f"{DOMAIN}_session_data_{entry_id}_{slugify(service)}"


class SessionStore:
    """Session cookies for one config entry (values are never logged or exported)."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, session_store_key(entry_id))

    async def async_load_cookies(self) -> dict[str, str]:
        try:
            stored = await self._store.async_load()
        except Exception:
            return {}
        if not isinstance(stored, dict):
            return {}
        return _session_cookies(stored.get("cookies"))

    async def async_save_cookies(self, cookies: dict[str, str]) -> None:
        await self._store.async_save({"cookies": _session_cookies(cookies)})

    async def async_clear(self) -> None:
        try:
            await self._store.async_remove()
        except Exception:
            await self._store.async_save({"cookies": {}})


class LegacySessionStore:
    """Read-only access to an original tauron_amiplus session store for migration."""

    def __init__(self, hass: HomeAssistant, original_entry_id: str) -> None:
        key = f"tauron_amiplus_session_data_{original_entry_id}_{slugify(CONST_URL_SERVICE)}"
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, key)

    async def async_load_cookies(self) -> dict[str, str]:
        try:
            stored = await self._store.async_load()
        except Exception:
            return {}
        if not isinstance(stored, dict):
            return {}
        return _session_cookies(stored.get("cookies"))


@dataclass(slots=True)
class LoginThrottleState:
    """Persisted coordinator-login throttle state (interactive flows are exempt)."""

    attempts: list[datetime] = field(default_factory=list)
    backoff_until: datetime | None = None
    consecutive_rate_limits: int = 0
    last_success: datetime | None = None

    def _prune(self, now: datetime) -> None:
        cutoff = now - LOGIN_THROTTLE_WINDOW
        self.attempts = [attempt for attempt in self.attempts if attempt > cutoff]

    def blocked(self, now: datetime) -> bool:
        return self.backoff_until is not None and now < self.backoff_until

    def record_attempt(self, now: datetime) -> None:
        self._prune(now)
        self.attempts.append(now)
        if len(self.attempts) >= LOGIN_THROTTLE_LIMIT:
            until = now + LOGIN_PROTECTIVE_BACKOFF
            if self.backoff_until is None or until > self.backoff_until:
                self.backoff_until = until
            self.attempts.clear()

    def record_rate_limit(self, now: datetime) -> None:
        self.consecutive_rate_limits += 1
        multiplier = 2 ** min(self.consecutive_rate_limits - 1, 3)
        duration = min(RATE_LIMIT_BACKOFF * multiplier, RATE_LIMIT_BACKOFF_CAP)
        until = now + duration
        if self.backoff_until is None or until > self.backoff_until:
            self.backoff_until = until

    def record_success(self, now: datetime) -> None:
        self.attempts.clear()
        self.backoff_until = None
        self.consecutive_rate_limits = 0
        self.last_success = now

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempts": [_iso(item) for item in self.attempts],
            "backoff_until": _iso(self.backoff_until),
            "consecutive_rate_limits": self.consecutive_rate_limits,
            "last_success": _iso(self.last_success),
        }

    @classmethod
    def from_dict(cls, data: Any) -> LoginThrottleState:
        if not isinstance(data, dict):
            return cls()
        attempts = data.get("attempts")
        parsed_attempts = (
            [parsed for item in attempts[:MAX_THROTTLE_ATTEMPTS] if (parsed := _parse_dt(item)) is not None]
            if isinstance(attempts, list)
            else []
        )
        raw_count = data.get("consecutive_rate_limits")
        count = min(raw_count, 64) if isinstance(raw_count, int) and raw_count >= 0 else 0
        return cls(
            attempts=parsed_attempts,
            backoff_until=_parse_dt(data.get("backoff_until")),
            consecutive_rate_limits=count,
            last_success=_parse_dt(data.get("last_success")),
        )


class ThrottleStore:
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_{entry_id}_login_throttle"
        )

    async def async_load(self) -> LoginThrottleState:
        try:
            return LoginThrottleState.from_dict(await self._store.async_load())
        except Exception:
            return LoginThrottleState()

    async def async_save(self, state: LoginThrottleState) -> None:
        await self._store.async_save(state.to_dict())

    async def async_clear(self) -> None:
        try:
            await self._store.async_remove()
        except Exception:
            await self._store.async_save({})
