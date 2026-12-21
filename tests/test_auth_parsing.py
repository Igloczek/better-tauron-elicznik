"""Pure parsing tests and authentication/session/throttle tests."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from custom_components.better_tauron_elicznik.auth import TauronAuth
from custom_components.better_tauron_elicznik.const import (
    CONF_SHOW_12_MONTHS,
    CONF_SHOW_BALANCED_YEAR,
    CONF_SHOW_CONFIGURABLE,
    CONF_SHOW_CONFIGURABLE_DATE,
    CONST_URL_SELECT_METER,
    CONST_URL_SERVICE,
)
from custom_components.better_tauron_elicznik.dates import (
    cache_cutoff,
    day_range,
    one_year_before,
    parse_date,
)
from custom_components.better_tauron_elicznik.exceptions import (
    TauronApiError,
    TauronApiUnavailable,
    TauronAuthError,
    TauronConsentError,
    TauronRateLimitError,
    TauronSchemaError,
)
from custom_components.better_tauron_elicznik.models import Dataset, HourlyEntry
from custom_components.better_tauron_elicznik.parsing import (
    balanced_datasets,
    balanced_summary,
    classify_response,
    looks_like_consent_page,
    looks_like_login_page,
    looks_like_maintenance,
    normalize_chart_payload,
    parse_login_form_action,
    parse_meters,
    parse_reading_payload,
    parse_tariff,
)
from custom_components.better_tauron_elicznik.store import (
    LoginThrottleState,
    SessionStore,
    ThrottleStore,
    session_store_key,
)
from tests.const import COOKIE_NAME, COOKIE_VALUE, METER_ID, PASSWORD, TARIFF, USERNAME
from tests.fakes import FakeResponse, FakeSession, set_cookie
from tests.helpers import (
    CONSENT_HTML,
    LOGIN_ACTION,
    LOGIN_ERROR_HTML,
    LOGIN_HTML,
    LOGIN_MAINTENANCE_HTML,
    RATE_LIMIT_HTML,
    UNEXPECTED_HTML,
    chart_payload,
    meter_page,
    reading_payload,
    select_page,
)


def test_parse_login_form_action_unescapes_and_handles_attribute_order() -> None:
    assert parse_login_form_action(LOGIN_HTML) == LOGIN_ACTION.replace("&amp;", "&")
    reordered = '<form action="/auth/login" method="post" id="kc-form-login"></form>'
    assert parse_login_form_action(reordered) == "/auth/login"
    assert parse_login_form_action("<html><body>no form</body></html>") is None


def test_parse_meters_and_tariff() -> None:
    meters = parse_meters(meter_page())
    assert [(meter.meter_id, meter.meter_name, meter.meter_type) for meter in meters] == [
        (METER_ID, "Home meter", "G"),
        ("3333_4444", "Business & Co", "WO"),
    ]
    assert parse_meters("<select></select>") == []
    assert parse_tariff(select_page(tariff="G13")) == "G13"
    assert parse_tariff("<html>no tariff</html>") is None


def test_response_classification() -> None:
    assert looks_like_maintenance(503, UNEXPECTED_HTML)
    assert looks_like_maintenance(200, LOGIN_MAINTENANCE_HTML)
    assert looks_like_maintenance(200, UNEXPECTED_HTML, "https://x/redirect_pwl")
    assert not looks_like_maintenance(200, '{"success":true,"data":{}}', CONST_URL_SERVICE)
    assert looks_like_login_page(LOGIN_HTML)
    assert looks_like_consent_page(CONSENT_HTML)
    assert classify_response(200, "application/json", '{"data": {}}', CONST_URL_SERVICE) == "json"
    assert classify_response(503, "text/html", UNEXPECTED_HTML, CONST_URL_SERVICE) == "maintenance_html"
    assert classify_response(200, "text/html", LOGIN_HTML, CONST_URL_SERVICE) == "login_html"
    assert classify_response(200, "text/html", CONSENT_HTML, CONST_URL_SERVICE) == "consent_html"
    assert classify_response(200, "text/html", UNEXPECTED_HTML, CONST_URL_SERVICE) == "unexpected_html"
    assert classify_response(200, "text/plain", "", CONST_URL_SERVICE) == "empty"


def test_dates_leap_and_cache_cutoff() -> None:
    assert one_year_before(date(2028, 2, 29)) == date(2027, 2, 28)
    assert one_year_before(datetime(2028, 2, 29, 12, 30)) == datetime(2027, 2, 28, 12, 30)
    assert one_year_before(date(2028, 3, 1)) == date(2027, 3, 1)
    today = date(2026, 12, 21)
    assert cache_cutoff({}, today) == today - timedelta(days=32)
    assert cache_cutoff({CONF_SHOW_12_MONTHS: True}, today) == date(2025, 12, 19)
    assert cache_cutoff({CONF_SHOW_BALANCED_YEAR: True}, today) == date(2025, 12, 30)
    configurable = date(2024, 5, 1)
    cutoff = cache_cutoff(
        {CONF_SHOW_CONFIGURABLE: True, CONF_SHOW_CONFIGURABLE_DATE: "2024-05-01"}, today
    )
    assert cutoff == configurable - timedelta(days=2)
    assert parse_date("2026-01-02") == date(2026, 1, 2)
    assert parse_date("02.01.2026") == date(2026, 1, 2)
    assert parse_date(date(2026, 1, 2)) == date(2026, 1, 2)
    assert parse_date(None) is None
    assert day_range(date(2026, 1, 1), date(2026, 1, 3)) == [
        date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)
    ]
    assert day_range(date(2026, 1, 3), date(2026, 1, 1)) == []


def test_normalize_chart_synthesizes_values_and_filters_nulls() -> None:
    payload = chart_payload(
        hours=4,
        ec_values=[1.0, None, 3.0, 4.0],
        use_values=True,
        chart_zones={"1": [True, True, False, False], "2": [False, False, True, True]},
        zone_names={"1": "T1", "2": "T2"},
    )
    day = normalize_chart_payload(payload, "2026-12-20")
    assert [entry.ec for entry in day.entries] == [1.0, 3.0, 4.0]
    assert [entry.zone for entry in day.entries] == ["1", "2", "2"]
    assert day.complete is False
    with pytest.raises(TauronSchemaError):
        normalize_chart_payload({"success": True, "data": {}})
    complete = normalize_chart_payload(chart_payload(hours=3), "2026-12-20")
    assert complete.complete is True
    assert complete.dataset().total == 6.0
    assert complete.dataset().date_range == "2026-12-20 - 2026-12-20"


def test_reading_parsing_skips_null_values() -> None:
    reading = parse_reading_payload(reading_payload(value=55.5, s1=None, s2=10.0, s3=None))
    assert reading is not None
    assert reading.value == 55.5
    assert reading.partials == {"S2": 10.0}
    assert parse_reading_payload({"data": [{"C": None}]}) is None
    with pytest.raises(TauronSchemaError):
        parse_reading_payload({"data": "bad"})


def test_balanced_summary_and_datasets() -> None:
    consumption = Dataset(
        entries=[
            HourlyEntry("2026-12-20", 1, "2", 10.0),
            HourlyEntry("2026-12-20", 2, "3", 4.0),
            HourlyEntry("2026-12-20", 3, "1", 1.0),
        ],
        zone_names={"1": "T1", "2": "T2"},
    )
    generation = Dataset(
        entries=[
            HourlyEntry("2026-12-20", 1, "2", 3.0),
            HourlyEntry("2026-12-20", 2, "3", 6.0),
            HourlyEntry("2026-12-20", 4, "1", 5.0),
        ],
        zone_names={"1": "T1"},
    )
    summary = balanced_summary(consumption, generation)
    assert summary.paired_hours == 2
    assert summary.unpaired_hours == 2
    assert summary.sum_consumption == 7.0
    assert summary.sum_generation == -2.0
    assert summary.balance == 5.0
    assert summary.zones["T2_consumption"] == 7.0
    assert summary.zones["zone_3_generation"] == -2.0
    assert summary.data_range == "2026-12-20 - 2026-12-20"
    balanced_c, balanced_g, unpaired = balanced_datasets(consumption, generation)
    assert unpaired == 2
    assert [entry.ec for entry in balanced_c.entries] == [7.0, 0.0]
    assert [entry.ec for entry in balanced_g.entries] == [0.0, 2.0]
    assert balanced_c.zone_names["1"] == "T1"


async def test_login_success_parses_meters_and_stores_cookies(
    hass, hass_storage, caplog: pytest.LogCaptureFixture
) -> None:
    session = FakeSession()
    session.route("GET", lambda url: url.path == "/login", lambda m, u, d, s: FakeResponse(text=LOGIN_HTML))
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
    store = SessionStore(hass, "entry-login")
    auth = TauronAuth(
        hass,
        USERNAME,
        PASSWORD,
        entry_id="entry-login",
        session=session,
        session_store=store,
        throttle_store=ThrottleStore(hass, "entry-login"),
    )
    with caplog.at_level("DEBUG"):
        tariff = await auth.async_ensure_authenticated(METER_ID)
    assert tariff == TARIFF
    assert [meter.meter_id for meter in auth.meters] == [METER_ID, "3333_4444"]
    assert await store.async_load_cookies() == {COOKIE_NAME: COOKIE_VALUE}
    ours = "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith(("custom_components.better_tauron_elicznik", "aiohttp"))
    )
    assert COOKIE_VALUE not in ours
    assert COOKIE_NAME not in ours
    assert auth.is_business is False
    assert auth.cookies_restored is False


@pytest.mark.parametrize(
    ("post_response", "post_status", "expected"),
    [
        (FakeResponse(text=LOGIN_ERROR_HTML), 200, TauronAuthError),
        (FakeResponse(text=RATE_LIMIT_HTML), 200, TauronRateLimitError),
        (FakeResponse(text=RATE_LIMIT_HTML), 429, TauronRateLimitError),
        (FakeResponse(status=503, text=LOGIN_MAINTENANCE_HTML), 503, TauronApiUnavailable),
        (FakeResponse(text=CONSENT_HTML), 200, TauronConsentError),
        (FakeResponse(text="<html>weird</html>"), 200, TauronApiError),
    ],
)
async def test_login_failures_are_typed(hass, post_response, post_status, expected) -> None:
    session = FakeSession()
    session.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
    session.route("POST", lambda url: url.path == "/realms/ext/login-act", post_response)
    auth = TauronAuth(hass, USERNAME, PASSWORD, session=session)
    with pytest.raises(expected):
        await auth.async_discover_meters()


async def test_login_page_missing_form_is_schema_error(hass) -> None:
    session = FakeSession()
    session.route(
        "GET",
        lambda url: url.path == "/login",
        FakeResponse(text='<html><form id="kc-form-login"><input name="password"></form></html>'),
    )
    auth = TauronAuth(hass, USERNAME, PASSWORD, session=session)
    with pytest.raises(TauronSchemaError):
        await auth.async_discover_meters()


async def test_session_restore_skips_login_and_maintenance_preserves_cookies(
    hass, hass_storage
) -> None:
    store = SessionStore(hass, "entry-restore")
    key = session_store_key("entry-restore")
    hass_storage[key] = {
        "version": 1,
        "key": key,
        "data": {"cookies": {COOKIE_NAME: COOKIE_VALUE, "KEYCLOAK_IDENTITY": "oidc-sentinel"}},
    }
    session = FakeSession()
    seen_cookie: list[str] = []

    def validate(method, url, data, sess):
        seen_cookie.extend(str(cookie.value) for cookie in sess.cookie_jar)
        return FakeResponse(text=meter_page())

    session.route("GET", lambda url: str(url).startswith(CONST_URL_SERVICE), validate)
    session.route(
        "POST",
        lambda url: str(url).startswith(CONST_URL_SELECT_METER),
        FakeResponse(text=select_page()),
    )
    auth = TauronAuth(
        hass,
        USERNAME,
        PASSWORD,
        entry_id="entry-restore",
        session=session,
        session_store=store,
        throttle_store=ThrottleStore(hass, "entry-restore"),
    )
    assert await auth.async_ensure_authenticated(METER_ID) == TARIFF
    assert COOKIE_VALUE in seen_cookie
    assert auth.cookies_restored is True
    assert not any(call[0] == "POST" and "/login" in call[1] for call in session.calls)
    assert await store.async_load_cookies() == {COOKIE_NAME: COOKIE_VALUE}
    assert "KEYCLOAK_IDENTITY" not in str(hass_storage[key]["data"])

    session2 = FakeSession()
    session2.route(
        "GET",
        lambda url: str(url).startswith(CONST_URL_SERVICE),
        FakeResponse(status=503, text=LOGIN_MAINTENANCE_HTML),
    )
    auth2 = TauronAuth(
        hass,
        USERNAME,
        PASSWORD,
        entry_id="entry-restore",
        session=session2,
        session_store=store,
        throttle_store=ThrottleStore(hass, "entry-restore"),
    )
    with pytest.raises(TauronApiUnavailable):
        await auth2.async_ensure_authenticated(METER_ID)
    assert await store.async_load_cookies() == {COOKIE_NAME: COOKIE_VALUE}
    assert len(session2.calls) == 1


async def test_invalid_session_logs_in_again(hass, hass_storage) -> None:
    store = SessionStore(hass, "entry-invalid")
    await store.async_save_cookies({"PHPSESSID": "old"})
    session = FakeSession()
    session.route("GET", lambda url: str(url).startswith(CONST_URL_SERVICE), FakeResponse(text=LOGIN_ERROR_HTML))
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
    auth = TauronAuth(
        hass,
        USERNAME,
        PASSWORD,
        entry_id="entry-invalid",
        session=session,
        session_store=store,
        throttle_store=ThrottleStore(hass, "entry-invalid"),
    )
    assert await auth.async_ensure_authenticated(METER_ID) == TARIFF
    assert await store.async_load_cookies() == {COOKIE_NAME: COOKIE_VALUE}


async def test_protective_throttle_persists_across_restart_and_bad_password_is_exempt(
    hass, hass_storage
) -> None:
    now_box = [datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)]

    def make_auth(session: FakeSession, password: str = PASSWORD) -> TauronAuth:
        return TauronAuth(
            hass,
            USERNAME,
            password,
            entry_id="entry-throttle",
            session=session,
            session_store=SessionStore(hass, "entry-throttle"),
            throttle_store=ThrottleStore(hass, "entry-throttle"),
            now=lambda: now_box[0],
        )

    failing = FakeSession()
    failing.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
    failing.route("POST", lambda url: url.path == "/realms/ext/login-act", FakeResponse(status=500, text="err"))
    auth = make_auth(failing)
    for _ in range(3):
        with pytest.raises(TauronApiError):
            await auth.async_ensure_authenticated(METER_ID)
    request_count = len(failing.calls)
    with pytest.raises(TauronRateLimitError):
        await auth.async_ensure_authenticated(METER_ID)
    assert len(failing.calls) == request_count
    assert await ThrottleStore(hass, "entry-throttle").async_load() is not None

    restarted = make_auth(failing)
    with pytest.raises(TauronRateLimitError):
        await restarted.async_ensure_authenticated(METER_ID)
    assert len(failing.calls) == request_count

    now_box[0] = now_box[0] + timedelta(minutes=31)
    success = FakeSession()
    success.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
    success.route(
        "POST",
        lambda url: url.path == "/realms/ext/login-act",
        lambda m, u, d, s: (
            set_cookie(s, COOKIE_NAME, COOKIE_VALUE, str(u)),
            FakeResponse(text=meter_page()),
        )[1],
    )
    success.route(
        "POST",
        lambda url: str(url).startswith(CONST_URL_SELECT_METER),
        FakeResponse(text=select_page()),
    )
    assert await make_auth(success).async_ensure_authenticated(METER_ID) == TARIFF

    await SessionStore(hass, "entry-throttle").async_clear()
    bad = FakeSession()
    bad.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
    bad.route("POST", lambda url: url.path == "/realms/ext/login-act", FakeResponse(text=LOGIN_ERROR_HTML))
    bad_auth = make_auth(bad, "wrong-password")
    for _ in range(4):
        with pytest.raises(TauronAuthError):
            await bad_auth.async_ensure_authenticated(METER_ID)
    throttle = await ThrottleStore(hass, "entry-throttle").async_load()
    assert throttle.blocked(now_box[0]) is False


async def test_rate_limit_backoff_doubles_and_persists(hass, hass_storage) -> None:
    now_box = [datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)]
    session = FakeSession()
    session.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
    session.route("POST", lambda url: url.path == "/realms/ext/login-act", FakeResponse(text=RATE_LIMIT_HTML))
    auth = TauronAuth(
        hass,
        USERNAME,
        PASSWORD,
        entry_id="entry-rate",
        session=session,
        session_store=SessionStore(hass, "entry-rate"),
        throttle_store=ThrottleStore(hass, "entry-rate"),
        now=lambda: now_box[0],
    )
    with pytest.raises(TauronRateLimitError):
        await auth.async_ensure_authenticated(METER_ID)
    first_until = auth.throttle_backoff_until
    assert first_until is not None
    assert first_until == now_box[0] + timedelta(minutes=30)
    state = await ThrottleStore(hass, "entry-rate").async_load()
    assert state.backoff_until == first_until
    now_box[0] = now_box[0] + timedelta(minutes=30, seconds=1)
    with pytest.raises(TauronRateLimitError):
        await auth.async_ensure_authenticated(METER_ID)
    second_until = auth.throttle_backoff_until
    assert second_until == now_box[0] + timedelta(minutes=60)
    assert ThrottleStore(hass, "entry-rate") is not None


def test_throttle_state_serialization_bounds() -> None:
    state = LoginThrottleState.from_dict({"attempts": ["bad", None], "consecutive_rate_limits": -2})
    assert state.attempts == []
    assert state.consecutive_rate_limits == 0
    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    for attempt in range(4):
        state.record_rate_limit(now + timedelta(hours=10 * attempt))
    last = state.backoff_until
    assert last is not None
    assert last - (now + timedelta(hours=30)) <= timedelta(hours=4)
    state.record_success(now)
    assert state.backoff_until is None
    assert state.attempts == []
