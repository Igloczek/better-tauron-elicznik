"""Client data fetching, outage classification, complete-day selection and cache tests."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.better_tauron_elicznik.cache import CacheStore, DailyDataCache
from custom_components.better_tauron_elicznik.client import TauronClient
from custom_components.better_tauron_elicznik.const import (
    CONF_SHOW_12_MONTHS,
    DOMAIN,
    CONF_SHOW_CONFIGURABLE,
    CONF_SHOW_CONFIGURABLE_DATE,
    CONST_DATE_FORMAT,
    CONST_URL_ENERGY,
    CONST_URL_READINGS,
    CONST_URL_SELECT_METER,
    DEFAULT_OPTIONS,
)
from custom_components.better_tauron_elicznik.exceptions import (
    TauronApiError,
    TauronApiUnavailable,
    TauronConsentError,
    TauronSchemaError,
    TauronSessionExpired,
)
from custom_components.better_tauron_elicznik.models import DataKind, Dataset, HourlyEntry
from tests.const import COOKIE_NAME, COOKIE_VALUE, METER_ID, PASSWORD, TARIFF, USERNAME
from tests.fakes import FakeResponse, FakeSession, set_cookie
from tests.helpers import (
    CONSENT_HTML,
    LOGIN_ERROR_HTML,
    LOGIN_HTML,
    chart_payload,
    meter_page,
    reading_payload,
    select_page,
)

NOW = datetime(2026, 12, 21, 10, 0, tzinfo=ZoneInfo("Europe/Warsaw"))
TODAY = date(2026, 12, 21)


def add_auth_routes(session: FakeSession) -> None:
    def validate(method, url, data, sess):
        if any(cookie.key == COOKIE_NAME for cookie in sess.cookie_jar):
            return FakeResponse(text=meter_page())
        return FakeResponse(text=LOGIN_ERROR_HTML)

    session.route(
        "GET",
        lambda url: str(url) == "https://elicznik.tauron-dystrybucja.pl",
        validate,
    )
    session.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
    session.route(
        "POST",
        lambda url: url.path == "/realms/ext/login-act",
        lambda m, u, d, s: (
            set_cookie(s, COOKIE_NAME, COOKIE_VALUE, str(u)),
            FakeResponse(text=meter_page()),
        )[1],
    )
    session.route(
        "POST",
        lambda url: str(url).startswith(CONST_URL_SELECT_METER),
        FakeResponse(text=select_page()),
    )


def parse_api_date(value: str) -> str:
    return datetime.strptime(value, CONST_DATE_FORMAT).strftime("%Y-%m-%d")


def add_data_routes(
    session: FakeSession,
    *,
    day_responses: dict[str, FakeResponse | Any] | None = None,
    default_day: Any = None,
    reading: Any = None,
) -> None:
    def energy(method: str, url: Any, data: Any, sess: FakeSession) -> Any:
        profile = data.get("profile")
        if profile == "full time":
            day_iso = parse_api_date(data["from"])
            response = (day_responses or {}).get(day_iso)
            if callable(response):
                return response(method, url, data, sess)
            if isinstance(response, FakeResponse):
                return response
            if isinstance(response, dict):
                return FakeResponse(json=response)
            if default_day is not None:
                return default_day(method, url, data, sess)
            return FakeResponse(json=chart_payload(date=day_iso))
        return FakeResponse(json=chart_payload(date=parse_api_date(data["from"]), hours=2, ec_values=[2.0, 3.0]))

    session.route("POST", lambda url: str(url).startswith(CONST_URL_ENERGY), energy)
    if isinstance(reading, FakeResponse):
        reading_handler: Any = reading
    elif callable(reading):
        reading_handler = reading
    else:
        reading_handler = FakeResponse(json=reading_payload() if reading is None else reading)
    session.route(
        "POST",
        lambda url: str(url).startswith(CONST_URL_READINGS),
        reading_handler,
    )


def make_client(hass, session: FakeSession, options: dict[str, Any] | None = None, entry_id: str = "entry-client") -> TauronClient:
    return TauronClient(
        hass,
        entry_id,
        USERNAME,
        PASSWORD,
        METER_ID,
        {**DEFAULT_OPTIONS, **(options or {})},
        session=session,
        now=lambda: NOW,
    )


async def test_fetch_happy_path_and_daily_total(hass, hass_storage) -> None:
    session = FakeSession()
    add_auth_routes(session)
    add_data_routes(session, default_day=lambda m, u, d, s: FakeResponse(json=chart_payload(date=parse_api_date(d["from"]))))
    client = make_client(hass, session)
    await client.async_initialize()
    data = await client.async_fetch()
    assert data.tariff == TARIFF
    assert data.consumption.daily is not None
    assert data.consumption.daily.total == sum(range(1, 25))
    assert data.consumption.daily_date == "2026-12-20"
    assert data.consumption.monthly is not None and data.consumption.monthly.total == 5.0
    assert data.consumption.last_30_days_hourly is not None
    assert len(data.consumption.last_30_days_hourly.entries) >= 24
    assert data.consumption.reading is not None
    assert data.consumption.reading.value == 1234.5
    assert data.generation.daily is None
    assert client.cache_summary()["days"]["consumption"] >= 30


async def test_last_complete_day_skips_empty_and_partial_days(hass, hass_storage) -> None:
    session = FakeSession()
    add_auth_routes(session)
    yesterday = "2026-12-20"
    two_days = "2026-12-19"
    three_days = "2026-12-18"
    empty = chart_payload(
        date=yesterday,
        hours=24,
        ec_values=[None] * 24,
        statuses=[None] * 24,
    )
    partial = chart_payload(
        date=two_days,
        hours=24,
        ec_values=[1.0] * 12 + [None] * 12,
        statuses=["0"] * 12 + [None] * 12,
    )
    complete = chart_payload(date=three_days, hours=24, ec_values=[2.0] * 24)
    day_map: dict[str, Any] = {
        yesterday: FakeResponse(json=empty),
        two_days: FakeResponse(json=partial),
        three_days: FakeResponse(json=complete),
    }
    add_data_routes(session, day_responses=day_map)
    client = make_client(hass, session)
    await client.async_initialize()
    data = await client.async_fetch()
    assert data.consumption.daily_date == three_days
    assert data.consumption.daily is not None
    assert data.consumption.daily.total == 48.0
    assert client.cache.get_day(DataKind.CONSUMPTION, yesterday) is None
    assert client.cache.get_day(DataKind.CONSUMPTION, two_days) is None
    assert client.cache.get_day(DataKind.CONSUMPTION, three_days) is not None


async def test_fallback_to_yesterday_when_no_complete_day(hass, hass_storage) -> None:
    session = FakeSession()
    add_auth_routes(session)
    yesterday = "2026-12-20"
    partial = chart_payload(
        date=yesterday,
        hours=24,
        ec_values=[5.0] * 12 + [None] * 12,
        statuses=["0"] * 12 + [None] * 12,
    )
    empty = chart_payload(date="2026-12-19", hours=24, ec_values=[None] * 24, statuses=[None] * 24)
    add_data_routes(
        session,
        day_responses={
            yesterday: FakeResponse(json=partial),
            "2026-12-19": FakeResponse(json=empty),
        },
        default_day=lambda m, u, d, s: FakeResponse(json=empty),
    )
    client = make_client(hass, session)
    await client.async_initialize()
    data = await client.async_fetch()
    assert data.consumption.daily_date == yesterday
    assert data.consumption.daily is not None
    assert data.consumption.daily.total == 60.0


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (FakeResponse(status=503, text="<!DOCTYPE html><html>503</html>"), TauronApiUnavailable),
        (FakeResponse(status=200, text=CONSENT_HTML), TauronConsentError),
        (FakeResponse(status=200, text="not json"), TauronApiError),
        (FakeResponse(status=200, text='{"success":false,"data":{}}'), TauronApiError),
        (FakeResponse(status=200, text='{"success":true,"data":{}}'), TauronSchemaError),
    ],
)
async def test_data_failures_are_typed(hass, hass_storage, response, error) -> None:
    session = FakeSession()
    add_auth_routes(session)
    add_data_routes(session, reading=response)
    client = make_client(hass, session)
    await client.async_initialize()
    with pytest.raises(error):
        await client.async_fetch()


async def test_session_expired_triggers_one_relogin_retry(hass, hass_storage) -> None:
    session = FakeSession()
    add_auth_routes(session)
    state = {"expired_once": False}

    def reading(method, url, data, sess):
        if not state["expired_once"]:
            state["expired_once"] = True
            return FakeResponse(text=LOGIN_HTML)
        return FakeResponse(json=reading_payload())

    add_data_routes(session, day_responses={}, default_day=None, reading=reading)
    client = make_client(hass, session)
    await client.async_initialize()
    data = await client.async_fetch()
    assert data.consumption.reading is not None
    login_posts = [call for call in session.calls if "/realms/ext/login-act" in call[1]]
    assert len(login_posts) == 2

    session2 = FakeSession()
    add_auth_routes(session2)
    add_data_routes(session2, reading=FakeResponse(text=LOGIN_HTML))
    client2 = make_client(hass, session2, entry_id="entry-expired")
    await client2.async_initialize()
    with pytest.raises(TauronSessionExpired):
        await client2.async_fetch()


async def test_parse_error_on_login_form_returns_typed_error(hass, hass_storage) -> None:
    session = FakeSession()
    add_auth_routes(session)
    add_data_routes(session, reading=FakeResponse(status=500, text="<html>500</html>"))
    client = make_client(hass, session)
    await client.async_initialize()
    with pytest.raises(TauronApiError):
        await client.async_fetch()


async def test_cache_persists_between_clients_and_clears(hass, hass_storage) -> None:
    session = FakeSession()
    add_auth_routes(session)
    add_data_routes(session, default_day=lambda m, u, d, s: FakeResponse(json=chart_payload(date=parse_api_date(d["from"]))))
    client = make_client(hass, session)
    await client.async_initialize()
    await client.async_fetch()
    cached = client.cache.get_day(DataKind.CONSUMPTION, "2026-12-20")
    assert cached is not None

    session2 = FakeSession()
    add_auth_routes(session2)
    add_data_routes(session2, default_day=lambda m, u, d, s: FakeResponse(json=chart_payload(date=parse_api_date(d["from"]))))
    client2 = make_client(hass, session2)
    await client2.async_initialize()
    await client2.async_fetch()
    full_time_dates = {
        call[2]["from"]
        for call in session2.calls
        if call[1].startswith(CONST_URL_ENERGY) and call[2].get("profile") == "full time"
    }
    assert "20.12.2026" not in full_time_dates
    assert client2.cache.get_day(DataKind.CONSUMPTION, "2026-12-20") is not None

    await client2.async_clear_cache()
    assert client2.cache_summary()["days"] == {"consumption": 0, "generation": 0}
    client3 = make_client(hass, FakeSession())
    await client3.async_initialize()
    assert client3.cache_summary()["days"] == {"consumption": 0, "generation": 0}


async def test_cache_store_rejects_wrong_meter_and_corrupt_data(hass, hass_storage) -> None:
    store = CacheStore(hass, "entry-corrupt")
    await store.async_save(DailyDataCache(meter_id="other", consumption={"2026-12-20": Dataset()}))
    assert (await store.async_load(METER_ID)).counts() == {"consumption": 0, "generation": 0}
    key = f"{DOMAIN}_entry-corrupt_daily_cache"
    hass_storage[key] = {
        "version": 1,
        "key": key,
        "data": {"version": 1, "meter_id": METER_ID, "consumption": "bad"},
    }
    assert (await store.async_load(METER_ID)).counts() == {"consumption": 0, "generation": 0}


async def test_feb_29_range_calculation_does_not_crash(hass, hass_storage) -> None:
    leap_now = datetime(2028, 2, 29, 10, 0, tzinfo=timezone.utc)
    session = FakeSession()
    add_auth_routes(session)
    requested_ranges: list[tuple[str, str]] = []

    def energy(method, url, data, sess):
        profile = data.get("profile")
        if profile == "full time":
            requested_ranges.append((data["from"], data["to"]))
            return FakeResponse(json=chart_payload(date=parse_api_date(data["from"]), hours=1, ec_values=[1.0]))
        return FakeResponse(json=chart_payload(date=parse_api_date(data["from"]), hours=1, ec_values=[1.0]))

    session.route("POST", lambda url: str(url).startswith(CONST_URL_ENERGY), energy)
    session.route(
        "POST",
        lambda url: str(url).startswith(CONST_URL_READINGS),
        FakeResponse(json=reading_payload()),
    )
    client = TauronClient(
        hass,
        "entry-leap",
        USERNAME,
        PASSWORD,
        METER_ID,
        {**DEFAULT_OPTIONS, CONF_SHOW_12_MONTHS: True},
        session=session,
        now=lambda: leap_now,
    )
    await client.async_initialize()
    data = await client.async_fetch()
    assert data.consumption.last_12_months_hourly is not None
    assert any(start == "28.02.2027" for start, _ in requested_ranges)


async def test_configurable_range_uses_start_date_and_keeps_cache(hass, hass_storage) -> None:
    session = FakeSession()
    add_auth_routes(session)
    requested: list[tuple[str, str, str]] = []

    def energy(method, url, data, sess):
        requested.append((data.get("profile", ""), data["from"], data["to"]))
        return FakeResponse(json=chart_payload(date=parse_api_date(data["from"]), hours=1, ec_values=[1.0]))

    session.route("POST", lambda url: str(url).startswith(CONST_URL_ENERGY), energy)
    session.route(
        "POST",
        lambda url: str(url).startswith(CONST_URL_READINGS),
        FakeResponse(json=reading_payload()),
    )
    # Only fetch a tiny configurable window by freezing "today" just after its start.
    now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    client = TauronClient(
        hass,
        "entry-config",
        USERNAME,
        PASSWORD,
        METER_ID,
        {
            **DEFAULT_OPTIONS,
            CONF_SHOW_CONFIGURABLE: True,
            CONF_SHOW_CONFIGURABLE_DATE: "2026-11-01",
        },
        session=session,
        now=lambda: now,
    )
    await client.async_initialize()
    await client.async_fetch()
    full_time_dates = {
        parse_api_date(start)
        for profile, start, _ in requested
        if profile == "full time"
    }
    assert "2026-11-01" in full_time_dates
    assert client.cache.get_day(DataKind.CONSUMPTION, "2026-11-01") is not None


def test_prune_cache_keeps_configured_range() -> None:
    cache = DailyDataCache(meter_id=METER_ID)
    old = Dataset(entries=[HourlyEntry("2024-05-01", 1, "1", 1.0)])
    recent = Dataset(entries=[HourlyEntry("2026-12-20", 1, "1", 1.0)])
    cache.add_day(DataKind.CONSUMPTION, "2024-05-01", old)
    cache.add_day(DataKind.CONSUMPTION, "2026-12-20", recent)
    cache.prune_before("2024-05-01")
    assert cache.get_day(DataKind.CONSUMPTION, "2024-05-01") is not None
    cache.prune_before("2024-05-02")
    assert cache.get_day(DataKind.CONSUMPTION, "2024-05-01") is None
    assert cache.get_day(DataKind.CONSUMPTION, "2026-12-20") is not None
    assert cache.span() == {"start": "2026-12-20", "end": "2026-12-20"}
