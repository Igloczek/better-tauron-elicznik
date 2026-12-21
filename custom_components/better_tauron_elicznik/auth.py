"""TAURON eLicznik authentication, session persistence and meter selection."""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlsplit

import aiohttp
from aiohttp import ClientSession, ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from yarl import URL

from .const import (
    CONF_METER_ID,
    CONST_REQUEST_HEADERS,
    CONST_URL_LOGIN,
    CONST_URL_SELECT_METER,
    CONST_URL_SERVICE,
    COOKIE_DOMAIN_SUFFIX,
    MAX_REDIRECTS,
    MAX_RESPONSE_BYTES,
    SESSION_COOKIE_NAMES,
    TRUSTED_HTTPS_HOSTS,
)
from .exceptions import (
    TauronApiError,
    TauronApiUnavailable,
    TauronAuthError,
    TauronConnectionError,
    TauronConsentError,
    TauronError,
    TauronRateLimitError,
    TauronSchemaError,
    TauronSessionExpired,
)
from .models import MeterInfo
from .parsing import (
    classify_response,
    looks_like_consent_page,
    looks_like_login_page,
    looks_like_maintenance,
    parse_login_form_action,
    parse_meters,
    parse_tariff,
    valid_meter_id,
)
from .store import LoginThrottleState, SessionStore, ThrottleStore

_LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT = 30
LOGIN_TIMEOUT = 15
_RATE_LIMIT_WORDS = ("przekroczono maksymalną liczbę logowań", "too many login", "too many attempts")
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}


def validate_trusted_url(raw: str, *, base: str | None = None) -> str:
    """Resolve and validate a URL extracted from HTML/redirects: exact HTTPS TAURON hosts only."""
    if not isinstance(raw, str) or not raw or any(ch in raw for ch in "\r\n\x00"):
        raise TauronApiError("untrusted_url")
    candidate = urljoin(base, raw) if base is not None else raw
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        raise TauronApiError("untrusted_url") from None
    if parsed.scheme.lower() != "https":
        raise TauronApiError("untrusted_url")
    if parsed.username is not None or parsed.password is not None:
        raise TauronApiError("untrusted_url")
    host = (parsed.hostname or "").lower()
    if host not in TRUSTED_HTTPS_HOSTS:
        raise TauronApiError("untrusted_url")
    try:
        port = parsed.port
    except ValueError:
        raise TauronApiError("untrusted_url") from None
    if port not in (None, 443):
        raise TauronApiError("untrusted_url")
    return candidate


def now_warsaw_aware() -> datetime:
    """Current aware UTC datetime; calendar helpers convert to Europe/Warsaw."""
    return datetime.now(timezone.utc)


class TauronAuth:
    """Owns one dedicated aiohttp session (never HA's shared client session)."""

    def __init__(
        self,
        hass: HomeAssistant,
        username: str,
        password: str,
        *,
        entry_id: str | None = None,
        session: ClientSession | None = None,
        session_store: SessionStore | None = None,
        throttle_store: ThrottleStore | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._hass = hass
        self._username = username
        self._password = password
        self._entry_id = entry_id
        self._session = session
        self._session_store = session_store
        self._throttle_store = throttle_store
        self._now = now or now_warsaw_aware
        self.meters: list[MeterInfo] = []
        self.tariff: str | None = None
        self.is_business = False
        self.cookies_restored = False
        self._loaded_stores = False
        self._restored_cookies: dict[str, str] = {}
        self._throttle: LoginThrottleState | None = None

    @property
    def session(self) -> ClientSession:
        if self._session is None:
            self._session = async_create_clientsession(self._hass)
        return self._session

    async def async_close(self) -> None:
        if self._session is not None:
            # HA sessions are detached, never closed: aiohttp_client wraps close() and logs
            # a deprecation warning; detach releases the session without touching HA's pool.
            self._session.detach()
            self._session = None

    async def _async_load_stores(self) -> None:
        if self._loaded_stores:
            return
        self._loaded_stores = True
        if self._entry_id is not None:
            if self._session_store is None:
                self._session_store = SessionStore(self._hass, self._entry_id)
            if self._throttle_store is None:
                self._throttle_store = ThrottleStore(self._hass, self._entry_id)
        if self._session_store is not None:
            loaded = await self._session_store.async_load_cookies()
            self._restored_cookies = {
                key: value for key, value in loaded.items() if key.lower() in SESSION_COOKIE_NAMES
            }
        if self._throttle_store is not None:
            self._throttle = await self._throttle_store.async_load()

    async def async_request(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        request_timeout: int = REQUEST_TIMEOUT,
    ) -> tuple[int, str, str | None, str]:
        """Bounded request with manual redirects: every hop HTTPS on a trusted host only.

        Password-carrying POST bodies are never re-sent across origins or on method-changing
        redirects, and response bodies are capped before decoding.
        """
        current = validate_trusted_url(url)
        current_method = method.upper()
        current_data = data
        current_params = params
        timeout = ClientTimeout(total=request_timeout, connect=min(10, request_timeout))
        redirect_index = 0
        while True:
            try:
                async with self.session.request(
                    current_method,
                    current,
                    data=current_data,
                    params=current_params,
                    headers=CONST_REQUEST_HEADERS,
                    timeout=timeout,
                    allow_redirects=False,
                ) as response:
                    status = response.status
                    headers = response.headers
                    final_url = validate_trusted_url(str(response.url) or current)
                    if status in _REDIRECT_STATUSES:
                        location = headers.get("Location")
                        if not location:
                            raise TauronApiError("untrusted_redirect", status=status)
                        if redirect_index >= MAX_REDIRECTS:
                            raise TauronApiError("too_many_redirects", status=status)
                        next_url = validate_trusted_url(location, base=final_url)
                        # Never resend a form credential body across origins or after a 301/302/303.
                        same_origin = (
                            urlsplit(next_url).netloc.lower() == urlsplit(final_url).netloc.lower()
                        )
                        if status == 303 or status == 301 or status == 302:
                            if current_method not in ("GET", "HEAD"):
                                current_method = "GET"
                                current_data = None
                        elif not same_origin:
                            current_method = "GET"
                            current_data = None
                        current = next_url
                        current_params = None
                        redirect_index += 1
                        continue
                    content_length = headers.get("Content-Length") or headers.get("content-length")
                    if content_length is not None:
                        try:
                            if int(content_length) > MAX_RESPONSE_BYTES:
                                raise TauronApiError("response_too_large", status=status)
                        except ValueError:
                            pass
                    raw = await response.content.read(MAX_RESPONSE_BYTES + 1)
                    if not isinstance(raw, (bytes, bytearray)):
                        raw = bytes(raw)  # defensive for test doubles
                    if len(raw) > MAX_RESPONSE_BYTES:
                        raise TauronApiError("response_too_large", status=status)
                    text = bytes(raw).decode("utf-8", errors="replace")
                    return status, text, headers.get("Content-Type") or headers.get("content-type"), final_url
            except TauronError:
                raise
            except TimeoutError:
                raise TauronConnectionError("timeout") from None
            except aiohttp.ClientError:
                raise TauronConnectionError("connection") from None
            except UnicodeError:
                raise TauronApiError("invalid_encoding") from None

    def _restore_cookie_jar(self) -> None:
        if not self._restored_cookies:
            return
        jar = self.session.cookie_jar
        jar.clear(lambda morsel: True)
        jar.update_cookies(self._restored_cookies, response_url=URL(CONST_URL_SERVICE))

    async def _async_save_cookies(self) -> None:
        if self._session_store is None:
            return
        cookies: dict[str, str] = {}
        for morsel in self.session.cookie_jar:
            domain = str(morsel["domain"] or "").lstrip(".").lower()
            key = str(morsel.key)
            if (
                key.lower() in SESSION_COOKIE_NAMES
                and (domain == COOKIE_DOMAIN_SUFFIX or domain.endswith("." + COOKIE_DOMAIN_SUFFIX))
            ):
                cookies[key] = str(morsel.value)
        await self._session_store.async_save_cookies(cookies)
        self._restored_cookies = dict(cookies)
        _LOGGER.debug("Stored %d session cookie(s)", len(cookies))

    async def _async_clear_cookies(self) -> None:
        self.session.cookie_jar.clear(lambda morsel: True)
        self._restored_cookies = {}
        if self._session_store is not None:
            await self._session_store.async_clear()

    async def _async_validate_session(self) -> tuple[bool, str]:
        """Validate stored cookies; maintenance preserves them and raises unavailable."""
        status, text, content_type, final_url = await self.async_request("GET", CONST_URL_SERVICE)
        if looks_like_maintenance(status, text, final_url):
            raise TauronApiUnavailable(
                "maintenance", status=status, signature=classify_response(status, content_type, text, final_url)
            )
        if status == 429:
            raise TauronRateLimitError("rate_limited", status=status)
        if status >= 500:
            raise TauronApiError(f"http_{status}", status=status, signature=classify_response(status, content_type, text, final_url))
        if status == 200 and not looks_like_login_page(text) and self._username.casefold() in text.casefold():
            self.meters = parse_meters(text)
            self.cookies_restored = True
            return True, text
        return False, text

    async def _async_perform_login(self) -> None:
        status, text, content_type, final_url = await self.async_request(
            "GET",
            CONST_URL_LOGIN,
            params={"service": CONST_URL_SERVICE},
            request_timeout=LOGIN_TIMEOUT,
        )
        if looks_like_maintenance(status, text, final_url):
            raise TauronApiUnavailable(
                "maintenance", status=status, signature=classify_response(status, content_type, text, final_url)
            )
        if status >= 400:
            raise TauronApiError(f"login_page_http_{status}", status=status)
        action = parse_login_form_action(text)
        if action is None:
            if looks_like_login_page(text):
                raise TauronSchemaError("login_form_missing")
            raise TauronApiError("login_form_missing", status=status)
        trusted_action = validate_trusted_url(action, base=final_url)

        login_status, login_text, login_content_type, login_url = await self.async_request(
            "POST",
            trusted_action,
            data={"username": self._username, "password": self._password, "credentialId": ""},
            request_timeout=LOGIN_TIMEOUT,
        )
        lower = login_text.casefold()
        if looks_like_maintenance(login_status, login_text, login_url):
            raise TauronApiUnavailable(
                "maintenance",
                status=login_status,
                signature=classify_response(login_status, login_content_type, login_text, login_url),
            )
        if login_status == 429 or any(word in lower for word in _RATE_LIMIT_WORDS):
            raise TauronRateLimitError("login_rate_limited", status=login_status)
        if login_status in (401, 403) or looks_like_login_page(login_text):
            raise TauronAuthError("invalid_auth", status=login_status)
        if login_status >= 400:
            raise TauronApiError(f"login_http_{login_status}", status=login_status)
        if self._username.casefold() not in login_text.casefold():
            if looks_like_consent_page(login_text):
                raise TauronConsentError(
                    "consent_page",
                    status=login_status,
                    signature=classify_response(login_status, login_content_type, login_text, login_url),
                )
            raise TauronApiError(
                "login_response_unexpected",
                status=login_status,
                signature=classify_response(login_status, login_content_type, login_text, login_url),
            )
        self.meters = parse_meters(login_text)
        await self._async_save_cookies()

    def _check_throttle(self) -> LoginThrottleState:
        if self._throttle is None:
            self._throttle = LoginThrottleState()
        return self._throttle

    async def _async_save_throttle(self) -> None:
        if self._throttle_store is not None and self._throttle is not None:
            await self._throttle_store.async_save(self._throttle)

    async def _async_login_with_throttle(self) -> None:
        await self._async_load_stores()
        throttle = self._check_throttle()
        now = self._now()
        if throttle.blocked(now):
            raise TauronRateLimitError("login_backoff")
        throttle.record_attempt(now)
        await self._async_save_throttle()
        try:
            await self._async_perform_login()
        except TauronRateLimitError:
            throttle.record_rate_limit(now)
            await self._async_save_throttle()
            raise
        except TauronAuthError:
            # Wrong credentials do not feed the restart-storm protective counter.
            if throttle.attempts:
                throttle.attempts.pop()
            await self._async_save_throttle()
            raise
        throttle.record_success(now)
        await self._async_save_throttle()

    async def _async_select_meter(self, meter_id: str) -> str:
        info = next((meter for meter in self.meters if meter.meter_id == meter_id), None)
        self.is_business = bool(info is not None and info.meter_type == "WO")
        safe_meter_id = valid_meter_id(meter_id)
        if safe_meter_id is None:
            raise TauronSchemaError("invalid_meter_id")
        status, text, content_type, final_url = await self.async_request(
            "POST",
            CONST_URL_SELECT_METER,
            data={"site[client]": safe_meter_id},
        )
        if looks_like_maintenance(status, text, final_url):
            raise TauronApiUnavailable(
                "maintenance", status=status, signature=classify_response(status, content_type, text, final_url)
            )
        if looks_like_login_page(text):
            raise TauronSessionExpired("session_expired", status=status)
        if status == 429:
            raise TauronRateLimitError("rate_limited", status=status)
        if status >= 400:
            raise TauronApiError(f"meter_select_http_{status}", status=status)
        self.tariff = parse_tariff(text) or "unknown"
        return self.tariff

    async def async_ensure_authenticated(self, meter_id: str) -> str:
        """Restore a stored session first, otherwise login with throttle, then select meter."""
        await self._async_load_stores()
        if self._restored_cookies:
            self._restore_cookie_jar()
            valid, _ = await self._async_validate_session()
            if valid:
                await self._async_save_cookies()
                return await self._async_select_meter(meter_id)
            await self._async_clear_cookies()
            self.cookies_restored = False
        await self._async_login_with_throttle()
        return await self._async_select_meter(meter_id)

    async def async_force_relogin(self, meter_id: str) -> str:
        await self._async_load_stores()
        await self._async_clear_cookies()
        self.cookies_restored = False
        await self._async_login_with_throttle()
        return await self._async_select_meter(meter_id)

    async def async_discover_meters(self) -> list[MeterInfo]:
        """Interactive config-flow login (no persisted throttle/session)."""
        await self._async_load_stores()
        await self._async_perform_login()
        return list(self.meters)

    async def async_select_meter(self, meter_id: str) -> str:
        """Select a meter after async_discover_meters using the same session."""
        if not self.meters:
            raise TauronSchemaError("no_meters")
        return await self._async_select_meter(meter_id)

    @staticmethod
    def normalize_meter_id(value: Any) -> str | None:
        return valid_meter_id(value)

    @property
    def throttle_backoff_until(self) -> datetime | None:
        return self._throttle.backoff_until if self._throttle is not None else None

    @property
    def meter_id_field(self) -> str:
        return CONF_METER_ID
