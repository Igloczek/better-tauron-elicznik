"""TAURON eLicznik data client: endpoints, daily cache, complete-day and range logic."""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any

from aiohttp import ClientSession
from homeassistant.core import HomeAssistant

from .auth import TauronAuth
from .cache import CacheStore, DailyDataCache
from .const import (
    CONF_SHOW_12_MONTHS,
    CONF_SHOW_BALANCED,
    CONF_SHOW_BALANCED_YEAR,
    CONF_SHOW_CONFIGURABLE,
    CONF_SHOW_CONFIGURABLE_DATE,
    CONF_SHOW_GENERATION,
    CONST_DATE_FORMAT,
    CONST_MAX_LOOKUP_RANGE,
    CONST_URL_ENERGY,
    CONST_URL_ENERGY_BUSINESS,
    CONST_URL_READINGS,
    DEFAULT_OPTIONS,
    MAX_RANGE_DAYS,
)
from .dates import (
    cache_cutoff,
    day_range,
    format_api_date,
    one_year_before,
    parse_date,
    today_warsaw,
)
from .exceptions import (
    TauronApiError,
    TauronApiUnavailable,
    TauronConnectionError,
    TauronConsentError,
    TauronError,
    TauronRateLimitError,
    TauronSchemaError,
    TauronSessionExpired,
)
from .models import (
    DataKind,
    DataSetBundle,
    Dataset,
    HealthState,
    HourlyEntry,
    NormalizedDay,
    RawData,
    Reading,
)
from .parsing import (
    classify_response,
    looks_like_consent_page,
    looks_like_login_page,
    looks_like_maintenance,
    merge_zone_names,
    normalize_chart_payload,
    parse_reading_payload,
)
from .store import SessionStore, ThrottleStore

_LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT = 30
_RATE_LIMIT_WORDS = ("przekroczono maksymalną liczbę logowań", "too many login", "too many attempts")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TauronClient:
    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str | None,
        username: str,
        password: str,
        meter_id: str,
        options: dict[str, Any] | None = None,
        *,
        session: ClientSession | None = None,
        session_store: SessionStore | None = None,
        throttle_store: ThrottleStore | None = None,
        cache_store: CacheStore | None = None,
        health: HealthState | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._hass = hass
        self._entry_id = entry_id
        self._meter_id = meter_id
        self._options: dict[str, Any] = {**DEFAULT_OPTIONS, **(options or {})}
        self._now = now or _utcnow
        self.health = health or HealthState()
        self._auth = TauronAuth(
            hass,
            username,
            password,
            entry_id=entry_id,
            session=session,
            session_store=session_store,
            throttle_store=throttle_store,
            now=self._now,
        )
        self._cache_store = cache_store
        if self._cache_store is None and entry_id is not None:
            self._cache_store = CacheStore(hass, entry_id)
        self._cache: DailyDataCache = DailyDataCache(meter_id=meter_id)
        self._cache_loaded = False

    @property
    def auth(self) -> TauronAuth:
        return self._auth

    @property
    def meter_id(self) -> str:
        return self._meter_id

    @property
    def cache(self) -> DailyDataCache:
        return self._cache

    async def async_initialize(self) -> None:
        await self._async_load_cache()

    async def _async_load_cache(self) -> None:
        if self._cache_loaded:
            return
        self._cache_loaded = True
        if self._cache_store is not None:
            self._cache = await self._cache_store.async_load(self._meter_id)

    async def async_clear_cache(self) -> None:
        await self._async_load_cache()
        self._cache.clear()
        if self._cache_store is not None:
            await self._cache_store.async_clear()

    def cache_summary(self) -> dict[str, Any]:
        return {
            "days": self._cache.counts(),
            "span": self._cache.span(),
        }

    async def _async_ensure_auth(self) -> str:
        try:
            return await self._auth.async_ensure_authenticated(self._meter_id)
        except TauronSessionExpired:
            return await self._auth.async_force_relogin(self._meter_id)

    async def _async_post_json_once(self, endpoint: str, url: str, payload: dict[str, str]) -> dict[str, Any]:
        status: int | None = None
        text = ""
        content_type: str | None = None
        final_url = url
        try:
            status, text, content_type, final_url = await self._auth.async_request(
                "POST", url, data=payload, request_timeout=REQUEST_TIMEOUT
            )
        except TauronConnectionError as err:
            self.health.record_endpoint(endpoint, None, None, err.reason)
            raise
        except TauronError as err:
            self.health.record_endpoint(endpoint, None, None, err.reason)
            raise

        signature = classify_response(status, content_type, text, final_url)
        self.health.record_endpoint(endpoint, status, content_type, signature)
        if looks_like_maintenance(status, text, final_url):
            raise TauronApiUnavailable("maintenance", status=status, signature=signature)
        lower = text.casefold()
        if status == 429 or any(word in lower for word in _RATE_LIMIT_WORDS):
            raise TauronRateLimitError("login_rate_limited", status=status)
        if looks_like_login_page(text):
            raise TauronSessionExpired("session_expired", status=status)
        if looks_like_consent_page(text):
            raise TauronConsentError("consent_page", status=status, signature=signature)
        if status != 200:
            raise TauronApiError(f"http_{status}", status=status, signature=signature)
        if signature != "json":
            raise TauronApiError("invalid_json", status=status, signature=signature)
        try:
            parsed = json.loads(text)
        except (ValueError, RecursionError):
            raise TauronApiError("invalid_json", status=status, signature=signature) from None
        if not isinstance(parsed, dict):
            raise TauronSchemaError("json_not_object", status=status, signature=signature)
        if parsed.get("success") is False:
            raise TauronApiError("api_error", status=status, signature=signature)
        if "data" not in parsed:
            raise TauronSchemaError("api_schema_mismatch", status=status, signature=signature)
        return parsed

    async def _async_post_json(self, endpoint: str, url: str, payload: dict[str, str]) -> dict[str, Any]:
        try:
            return await self._async_post_json_once(endpoint, url, payload)
        except TauronSessionExpired:
            _LOGGER.debug("Session expired during %s; logging in again once", endpoint)
            await self._auth.async_force_relogin(self._meter_id)
            return await self._async_post_json_once(endpoint, url, payload)

    def _chart_url(self) -> str:
        return CONST_URL_ENERGY_BUSINESS if self._auth.is_business else CONST_URL_ENERGY

    async def _async_chart(self, endpoint: str, payload: dict[str, str]) -> dict[str, Any]:
        return await self._async_post_json(endpoint, self._chart_url(), payload)

    @staticmethod
    def _chart_payload(
        kind: DataKind,
        date_from: date,
        date_to: date,
        profile: str,
    ) -> dict[str, str]:
        return {
            "from": date_from.strftime(CONST_DATE_FORMAT),
            "to": date_to.strftime(CONST_DATE_FORMAT),
            "profile": profile,
            "type": "oze" if kind == DataKind.GENERATION else "consum",
            "energy": "2" if kind == DataKind.GENERATION else "1",
        }

    async def _async_get_day(self, kind: DataKind, day: date, day_iso: str) -> NormalizedDay | None:
        await self._async_load_cache()
        cached = self._cache.get_day(kind, day_iso)
        if cached is not None:
            return NormalizedDay(entries=list(cached.entries), zone_names=dict(cached.zone_names), complete=True)
        payload = self._chart_payload(kind, day, day, "full time")
        endpoint = f"daily_{kind.value}"
        raw = await self._async_chart(endpoint, payload)
        normalized = normalize_chart_payload(raw, day_iso)
        if normalized.complete and normalized.entries:
            self._cache.add_day(kind, day_iso, normalized.dataset())
            if self._cache_store is not None:
                self._cache_store.schedule_save(self._cache)
        return normalized

    async def async_get_range(self, kind: DataKind, start: date, end: date) -> Dataset | None:
        await self._async_load_cache()
        return await self._async_get_range(kind, start, end)

    async def _async_get_range(self, kind: DataKind, start: date, end: date) -> Dataset | None:
        if end >= start and (end - start).days + 1 > MAX_RANGE_DAYS:
            raise TauronApiError("range_too_large")
        entries: list[HourlyEntry] = []
        zone_names: dict[str, str] = {}
        for day in day_range(start, end):
            day_iso = format_api_date(day)
            normalized = await self._async_get_day(kind, day, day_iso)
            if normalized is None or not normalized.entries:
                continue
            merge_zone_names(zone_names, normalized.zone_names)
            entries.extend(normalized.entries)
        if not entries:
            return None
        entries.sort(key=lambda entry: (entry.date, entry.hour))
        return Dataset(entries=entries, zone_names=zone_names)

    async def _async_find_daily(
        self, today: date, need_generation: bool
    ) -> tuple[date | None, NormalizedDay | None, NormalizedDay | None]:
        fallback: tuple[date | None, NormalizedDay | None, NormalizedDay | None] | None = None
        for offset in range(1, CONST_MAX_LOOKUP_RANGE + 1):
            day = today - timedelta(days=offset)
            day_iso = format_api_date(day)
            consumption = await self._async_get_day(DataKind.CONSUMPTION, day, day_iso)
            generation = (
                await self._async_get_day(DataKind.GENERATION, day, day_iso) if need_generation else None
            )
            complete = bool(
                consumption
                and consumption.complete
                and (
                    not need_generation
                    or (generation is not None and generation.complete)
                )
            )
            if complete:
                return day, consumption, generation
            if fallback is None and (consumption is not None or generation is not None):
                fallback = (day, consumption, generation)
        if fallback is not None:
            return fallback
        return None, None, None

    async def _async_get_reading(self, kind: DataKind) -> Reading | None:
        today = today_warsaw(self._now())
        date_from = today - timedelta(days=CONST_MAX_LOOKUP_RANGE)
        payload = {
            "from": date_from.strftime(CONST_DATE_FORMAT),
            "to": today.strftime(CONST_DATE_FORMAT),
            "type": "energia-oddana" if kind == DataKind.GENERATION else "energia-pobrana",
        }
        raw = await self._async_post_json(f"reading_{kind.value}", CONST_URL_READINGS, payload)
        return parse_reading_payload(raw)

    async def _async_get_profile_dataset(
        self, kind: DataKind, start: date, end: date, profile: str
    ) -> Dataset | None:
        raw = await self._async_chart(f"{profile}_{kind.value}", self._chart_payload(kind, start, end, profile))
        normalized = normalize_chart_payload(raw)
        if not normalized.entries:
            return None
        return normalized.dataset()

    async def _async_build_bundle(
        self,
        kind: DataKind,
        today: date,
        daily: tuple[date | None, NormalizedDay | None, NormalizedDay | None],
        daily_kind: NormalizedDay | None,
    ) -> DataSetBundle:
        bundle = DataSetBundle()
        try:
            bundle.reading = await self._async_get_reading(kind)
        except TauronSchemaError:
            raise
        if daily[0] is not None:
            dataset = daily_kind.dataset() if daily_kind and daily_kind.entries else None
            if dataset is not None:
                bundle.daily = dataset
                bundle.daily_date = format_api_date(daily[0])
        month_start = today.replace(day=1)
        month_end = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        year_start = date(today.year, 1, 1)
        year_end = date(today.year, 12, 31)
        bundle.monthly = await self._async_get_profile_dataset(kind, month_start, month_end, "month")
        bundle.yearly = await self._async_get_profile_dataset(kind, year_start, year_end, "year")
        bundle.month_hourly = await self._async_get_range(kind, month_start, today)
        bundle.last_30_days_hourly = await self._async_get_range(kind, today - timedelta(days=30), today)
        if self._options.get(CONF_SHOW_12_MONTHS):
            start = one_year_before(today)
            if not isinstance(start, date):
                raise TauronSchemaError("last_12_months_range")
            bundle.last_12_months_hourly = await self._async_get_range(kind, start, today)
        if self._options.get(CONF_SHOW_BALANCED_YEAR):
            bundle.year_hourly = await self._async_get_range(kind, year_start, today)
        configurable = parse_date(self._options.get(CONF_SHOW_CONFIGURABLE_DATE))
        if (
            self._options.get(CONF_SHOW_CONFIGURABLE)
            and configurable is not None
            and today - timedelta(days=MAX_RANGE_DAYS) <= configurable <= today
        ):
            bundle.configurable_hourly = await self._async_get_range(kind, configurable, today)
        return bundle

    async def async_fetch(self) -> RawData:
        """Fetch one complete update; raises typed errors, retaining cache on interruption."""
        now = self._now()
        await self._async_load_cache()
        tariff = await self._async_ensure_auth()
        today = today_warsaw(now)
        need_generation = bool(
            self._options.get(CONF_SHOW_GENERATION)
            or self._options.get(CONF_SHOW_BALANCED)
            or self._options.get(CONF_SHOW_BALANCED_YEAR)
        )
        daily = await self._async_find_daily(today, need_generation)
        consumption_bundle = await self._async_build_bundle(
            DataKind.CONSUMPTION, today, daily, daily[1]
        )
        partial_errors: dict[str, str] = {}
        if need_generation:
            try:
                generation_bundle = await self._async_build_bundle(
                    DataKind.GENERATION, today, daily, daily[2]
                )
            except (TauronApiError, TauronSchemaError) as err:
                partial_errors[DataKind.GENERATION.value] = err.reason
                generation_bundle = DataSetBundle()
        else:
            generation_bundle = DataSetBundle()
        self.health.partial_errors = dict(partial_errors)
        cutoff = cache_cutoff(self._options, today)
        self._cache.prune_before(format_api_date(cutoff))
        if self._cache_store is not None:
            await self._cache_store.async_save(self._cache)
        return RawData(
            tariff=self._auth.tariff or tariff,
            consumption=consumption_bundle,
            generation=generation_bundle,
            fetched_at=now,
            partial_errors=partial_errors,
        )
