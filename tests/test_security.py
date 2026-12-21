"""Security regression tests: hostile URLs, bounded parsing, redaction and input bounds."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr

import custom_components.better_tauron_elicznik as integration
from custom_components.better_tauron_elicznik import auth as auth_module
from custom_components.better_tauron_elicznik.cache import CacheStore
from custom_components.better_tauron_elicznik.client import TauronClient
from custom_components.better_tauron_elicznik.const import (
    CONF_SHOW_CONFIGURABLE,
    CONF_SHOW_CONFIGURABLE_DATE,
    CONST_URL_ENERGY,
    CONST_URL_SERVICE,
    DEFAULT_OPTIONS,
    DOMAIN,
    MAX_CHART_ENTRIES,
    MAX_METERS,
    MAX_RANGE_DAYS,
)
from custom_components.better_tauron_elicznik.diagnostics import async_get_config_entry_diagnostics
from custom_components.better_tauron_elicznik.exceptions import (
    TauronApiError,
    TauronConnectionError,
    TauronSchemaError,
)
from custom_components.better_tauron_elicznik.models import (
    DataKind,
    DataSetBundle,
    Dataset,
    HourlyEntry,
    RawData,
    Reading,
)
from custom_components.better_tauron_elicznik.options_flow import validate_config_options
from custom_components.better_tauron_elicznik.parsing import (
    normalize_chart_payload,
    parse_login_form_action,
    parse_meters,
    parse_tariff,
    valid_meter_id,
)
from custom_components.better_tauron_elicznik.store import SessionStore
from tests.const import (
    COOKIE_NAME,
    COOKIE_VALUE,
    ENTRY_DATA,
    METER_ID,
    PASSWORD,
    TARIFF,
    USERNAME,
)
from tests.fakes import FakeResponse, FakeSession, set_cookie
from tests.harness import MockConfigEntry
from tests.helpers import (
    LOGIN_HTML,
    chart_payload,
    meter_page,
)

SENTINELS = (USERNAME, PASSWORD, METER_ID, COOKIE_VALUE)

pytestmark = pytest.mark.usefixtures("recorder_mock")


def hostile_login(action: str) -> str:
    return (
        '<!DOCTYPE html><html><body><form id="kc-form-login" method="post" '
        f'action="{action}"><input name="username"><input name="password"></form></body></html>'
    )


def _auth_with_login_response(response: FakeResponse) -> tuple[Any, FakeSession]:
    session = FakeSession()
    session.route("GET", lambda url: url.path == "/login", response)
    auth = auth_module.TauronAuth(None, USERNAME, PASSWORD, session=session)  # type: ignore[arg-type]
    return auth, session


@pytest.mark.parametrize(
    "action",
    [
        "https://evil.example/steal",
        "http://logowanie.tauron-dystrybucja.pl/realms/ext/login-act",
        "https://logowanie.tauron-dystrybucja.pl.evil.example/realms/ext/login-act",
        "https://logowanie.tauron-dystrybucja.pl:8443/realms/ext/login-act",
        "https://user:pass@logowanie.tauron-dystrybucja.pl/realms/ext/login-act",
        "//evil.example/realms/ext/login-act",
        "javascript:alert(1)",
    ],
)
async def test_login_rejects_untrusted_or_downgraded_form_action(action: str) -> None:
    auth, session = _auth_with_login_response(FakeResponse(text=hostile_login(action)))
    with pytest.raises(TauronApiError) as info:
        await auth.async_discover_meters()
    assert info.value.reason == "untrusted_url"
    assert [call[0] for call in session.calls] == ["GET"]
    trace = "".join(traceback.format_exception(info.value))
    for secret in (*SENTINELS, "evil.example", action):
        assert secret not in str(info.value)
        assert secret not in trace


async def test_relative_form_action_resolves_against_trusted_page() -> None:
    session = FakeSession()
    session.route(
        "GET",
        lambda url: url.path == "/login",
        FakeResponse(
            text=hostile_login("/realms/ext/login-act?execution=abc&amp;tab=1"),
            url="https://logowanie.tauron-dystrybucja.pl/login",
        ),
    )
    session.route(
        "POST",
        lambda url: url.path == "/realms/ext/login-act",
        lambda m, u, d, s: (
            set_cookie(s, COOKIE_NAME, COOKIE_VALUE, str(u)),
            FakeResponse(text=meter_page()),
        )[1],
    )
    auth = auth_module.TauronAuth(None, USERNAME, PASSWORD, session=session)  # type: ignore[arg-type]
    meters = await auth.async_discover_meters()
    assert [meter.meter_id for meter in meters] == [METER_ID, "3333_4444"]
    posts = [call for call in session.calls if call[0] == "POST"]
    assert len(posts) == 1
    assert posts[0][1].startswith("https://logowanie.tauron-dystrybucja.pl/realms/ext/login-act")
    assert "execution=abc&tab=1" in posts[0][1]


@pytest.mark.parametrize(
    "location",
    [
        "https://evil.example/collect",
        "http://logowanie.tauron-dystrybucja.pl/realms/ext/login-act",
        "https://logowanie.tauron-dystrybucja.pl.evil.example/collect",
    ],
)
async def test_redirect_to_untrusted_host_never_contacted(location: str) -> None:
    session = FakeSession()
    session.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
    session.route(
        "POST",
        lambda url: url.path == "/realms/ext/login-act",
        FakeResponse(status=302, headers={"Location": location}),
    )
    auth = auth_module.TauronAuth(None, USERNAME, PASSWORD, session=session)  # type: ignore[arg-type]
    with pytest.raises(TauronApiError) as info:
        await auth.async_discover_meters()
    assert info.value.reason == "untrusted_url"
    assert [call[0] for call in session.calls] == ["GET", "POST"]
    assert all("evil.example" not in call[1] for call in session.calls)
    for secret in (*SENTINELS, "evil.example", location):
        assert secret not in str(info.value)


async def test_cross_host_trusted_post_redirect_drops_credential_body() -> None:
    session = FakeSession()
    session.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
    session.route(
        "POST",
        lambda url: url.path == "/realms/ext/login-act",
        FakeResponse(
            status=307,
            headers={"Location": f"{CONST_URL_SERVICE}/after-login"},
        ),
    )
    session.route(
        "GET",
        lambda url: str(url) == f"{CONST_URL_SERVICE}/after-login",
        FakeResponse(text=meter_page()),
    )
    auth = auth_module.TauronAuth(None, USERNAME, PASSWORD, session=session)  # type: ignore[arg-type]
    await auth.async_discover_meters()
    assert [call[0] for call in session.calls] == ["GET", "POST", "GET"]
    assert session.calls[1][2] == {"username": USERNAME, "password": PASSWORD, "credentialId": ""}
    assert session.calls[2][2] is None


async def test_redirect_loop_is_bounded() -> None:
    session = FakeSession()
    session.route(
        "GET",
        lambda url: url.path == "/login",
        FakeResponse(status=302, headers={"Location": "https://logowanie.tauron-dystrybucja.pl/login"}),
    )
    auth = auth_module.TauronAuth(None, USERNAME, PASSWORD, session=session)  # type: ignore[arg-type]
    with pytest.raises(TauronApiError) as info:
        await auth.async_discover_meters()
    assert info.value.reason == "too_many_redirects"
    assert len(session.calls) <= 7


async def test_oversized_response_is_rejected_before_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth_module, "MAX_RESPONSE_BYTES", 64)
    auth, session = _auth_with_login_response(FakeResponse(text="x" * 65))
    with pytest.raises(TauronApiError) as info:
        await auth.async_discover_meters()
    assert info.value.reason == "response_too_large"
    assert [call[0] for call in session.calls] == ["GET"]

    session2 = FakeSession()
    session2.route(
        "GET",
        lambda url: url.path == "/login",
        FakeResponse(text="ok", headers={"Content-Length": "1000"}),
    )
    auth2 = auth_module.TauronAuth(None, USERNAME, PASSWORD, session=session2)  # type: ignore[arg-type]
    with pytest.raises(TauronApiError) as info2:
        await auth2.async_discover_meters()
    assert info2.value.reason == "response_too_large"


async def test_network_errors_do_not_chain_or_expose_secrets(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class FailingSession(FakeSession):
        def request(self, *args: Any, **kwargs: Any) -> FakeResponse:
            raise aiohttp.ClientConnectionError(f"boom {USERNAME} {PASSWORD} {METER_ID}")

    session = FailingSession()
    auth = auth_module.TauronAuth(None, USERNAME, PASSWORD, session=session)  # type: ignore[arg-type]
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(TauronConnectionError) as info:
            await auth.async_discover_meters()
    assert info.value.reason == "connection"
    assert info.value.__cause__ is None
    rendered = "".join(traceback.format_exception(info.value))
    for secret in SENTINELS:
        assert secret not in rendered
        assert secret not in str(info.value)
    assert caplog.records == []


async def test_malformed_and_deep_json_are_typed_schema_errors(hass: HomeAssistant) -> None:
    session = FakeSession()
    auth = auth_module.TauronAuth(hass, USERNAME, PASSWORD, session=session)
    client = TauronClient(hass, "entry-json", USERNAME, PASSWORD, METER_ID, session=session)
    for body, expected in (
        ("{bad", TauronApiError),
        ("[" * 1500 + "]" * 1500, (TauronApiError, TauronSchemaError)),
        ("[1,2]", TauronSchemaError),
        ('{"success": true}', TauronSchemaError),
    ):
        session.routes.clear()
        session.routes.append(
            (
                "POST",
                lambda url: str(url).startswith(CONST_URL_ENERGY),
                lambda m, u, d, s, body=body: FakeResponse(text=body),
            )
        )
        with pytest.raises(expected):
            await client._async_post_json_once("test", CONST_URL_ENERGY, {"a": "b"})
    assert auth is not None


def test_hostile_html_parsers_are_linear_and_bounded() -> None:
    hostile = "<form " * 40_000 + "<option value='" + "a" * 100_000
    started = time.monotonic()
    assert parse_login_form_action(hostile) is None or len(parse_login_form_action(hostile) or "") < 1_000_000
    assert parse_meters(hostile) == []
    assert parse_tariff("Tariff: '" + "A" * 500_000 + "'") is None
    assert time.monotonic() - started < 3.0

    options = "".join(
        f"<option value='{index}' data-data='{{\"type\": \"G\"}}'>Meter {index}</option>"
        for index in range(MAX_METERS + 50)
    )
    meters = parse_meters(f"<select>{options}</select>")
    assert len(meters) == MAX_METERS
    assert parse_meters("<option value='x' data-data='" + "{" * 1000 + "'>x</option>")[0].meter_type == ""
    assert valid_meter_id("1111_2222") == "1111_2222"
    assert valid_meter_id("bad id") is None
    assert valid_meter_id("a" * 200) is None


def test_oversized_or_nonfinite_chart_data_is_bounded() -> None:
    entries = [{"EC": 1.0, "Date": "2026-12-20", "Hour": (index % 24) + 1, "Zone": "1", "Status": "0"} for index in range(MAX_CHART_ENTRIES + 100)]
    payload = {"success": True, "data": {"allData": entries, "zonesName": {"1": "T1"}}}
    normalized = normalize_chart_payload(payload, "2026-12-20")
    assert len(normalized.entries) <= MAX_CHART_ENTRIES
    bad = chart_payload(hours=2, ec_values=[float("nan"), float("inf")])
    normalized_bad = normalize_chart_payload(bad, "2026-12-20")
    assert normalized_bad.entries == []
    assert normalized_bad.complete is False


def test_strict_date_hour_validation_and_daily_date_preference() -> None:
    week_date = {"EC": 1.0, "Date": "2026-W01-1", "Hour": 1, "Status": "0"}
    assert normalize_chart_payload({"data": {"allData": [week_date]}}).complete is False
    for hour in (True, 1.5, float("nan"), [], "1.5"):
        bad = normalize_chart_payload(
            {
                "data": {
                    "allData": [
                        {"EC": 1.0, "Date": "2026-12-20", "Hour": hour, "Status": "0"}
                    ]
                }
            }
        )
        assert bad.entries == []
        assert bad.complete is False
    timestamped = normalize_chart_payload(
        {
            "data": {
                "allData": [
                    {"EC": 1.0, "Date": "2026-12-20T00:00:00", "Hour": 1, "Status": "0"}
                ]
            }
        }
    )
    assert timestamped.entries == []
    assert timestamped.complete is False
    preferred = normalize_chart_payload(
        {
            "data": {
                "allData": [
                    {"EC": 1.0, "Date": "2026-12-20T00:00:00", "Hour": 1, "Status": "0"}
                ]
            }
        },
        "2026-12-20",
    )
    assert preferred.complete is True
    assert preferred.entries[0].date == "2026-12-20"
    integral = normalize_chart_payload(
        {"data": {"allData": [{"EC": 1.0, "Date": "2026-12-20", "Hour": 2.0, "Status": "0"}]}}
    )
    assert integral.complete is True
    assert integral.entries[0].hour == 2
    too_many_hours = normalize_chart_payload(
        {"data": {"allData": [{"EC": 1.0, "Date": "2026-12-20", "Status": "0"}] * 25}}
    )
    assert len(too_many_hours.entries) == 24
    assert too_many_hours.complete is False

    for bad_entry in (
        ["2026-W01-1", 1, "1", 1.0],
        ["2026-12-20", True, "1", 1.0],
        ["2026-12-20", 1.5, "1", 1.0],
        ["2026-12-20", "1.5", "1", 1.0],
        ["2026-12-20", "bad", "1", 1.0],
        ["2026-12-20", [], "1", 1.0],
    ):
        assert Dataset.from_cache({"entries": [bad_entry]}) is None
    assert Dataset.from_cache({"entries": [["2026-12-20", "1", "1", 1.0]]}) is not None
    assert Dataset.from_cache({"entries": [["2026-12-20", 1.0, "1", 1.0]]}) is not None


def test_config_date_validation_bounds() -> None:
    today = date(2026, 12, 21)
    base = {"show_configurable_sensors": True}
    assert validate_config_options(
        {**base, CONF_SHOW_CONFIGURABLE_DATE: "2099-01-01"}, today=today
    )[CONF_SHOW_CONFIGURABLE_DATE] == "future_start_date"
    assert validate_config_options(
        {**base, CONF_SHOW_CONFIGURABLE_DATE: "2000-01-01"}, today=today
    )[CONF_SHOW_CONFIGURABLE_DATE] == "start_date_too_old"
    assert validate_config_options(
        {**base, CONF_SHOW_CONFIGURABLE_DATE: "2026-01-01"}, today=today
    ) == {}
    assert validate_config_options({CONF_SHOW_CONFIGURABLE: False}) == {}


async def test_range_guard_refuses_unbounded_ranges(hass: HomeAssistant) -> None:
    session = FakeSession()
    client = TauronClient(hass, "entry-range", USERNAME, PASSWORD, METER_ID, session=session)
    with pytest.raises(TauronApiError) as info:
        await client.async_get_range(
            DataKind.CONSUMPTION,
            date(2026, 12, 21) - timedelta(days=MAX_RANGE_DAYS + 1),
            date(2026, 12, 21),
        )
    assert info.value.reason == "range_too_large"
    assert session.calls == []


def _raw_data() -> RawData:
    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    dataset = Dataset(entries=[HourlyEntry("2026-12-20", 1, "1", 2.0)], zone_names={"1": "Cała doba"})
    return RawData(
        tariff=TARIFF,
        consumption=DataSetBundle(
            reading=Reading(value=100.0, date="2026-12-20"),
            daily=dataset,
            daily_date="2026-12-20",
            monthly=dataset,
            yearly=dataset,
            last_30_days_hourly=dataset,
        ),
        generation=DataSetBundle(),
        fetched_at=now,
    )


async def _setup_integration(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> tuple[MockConfigEntry, Any]:
    fetch = AsyncMock(return_value=_raw_data())
    monkeypatch.setattr(TauronClient, "async_fetch", fetch)
    await integration.async_setup(hass, {})
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=METER_ID,
        data=dict(ENTRY_DATA),
        options={**DEFAULT_OPTIONS, "show_generation_sensors": True},
        title="eLicznik Home",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for _ in range(50):
        if entry.runtime_data.coordinator.last_update_success:
            break
        await asyncio.sleep(0)
    assert entry.runtime_data.coordinator.last_update_success
    return entry, fetch


async def test_no_secret_redaction_leaks_in_logs_diagnostics_attrs_or_cache(
    hass: HomeAssistant,
    hass_storage,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG):
        entry, _ = await _setup_integration(hass, monkeypatch)
        await SessionStore(hass, entry.entry_id).async_save_cookies(
            {COOKIE_NAME: COOKIE_VALUE, "KEYCLOAK_IDENTITY": "oidc-sentinel"}
        )
        client = entry.runtime_data.coordinator.client
        client.cache.add_day(
            DataKind.CONSUMPTION,
            "2026-12-20",
            Dataset(entries=[HourlyEntry("2026-12-20", 1, "1", 1.0)], zone_names={"1": "T1"}),
        )
        await CacheStore(hass, entry.entry_id).async_save(client.cache)
        await hass.async_block_till_done()
        diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    diagnostics_text = json.dumps(diagnostics)
    for secret in (*SENTINELS, "oidc-sentinel", "KEYCLOAK_IDENTITY"):
        assert secret not in diagnostics_text
    assert diagnostics["config_entry"]["title"] == "**REDACTED**"
    assert diagnostics["config_entry"]["unique_id"] == "**REDACTED**"

    for state in hass.states.async_all():
        attrs = json.dumps(state.attributes, default=str)
        for secret in (*SENTINELS, "oidc-sentinel", "KEYCLOAK_IDENTITY"):
            assert secret not in attrs, (state.entity_id, secret)

    cache_key = f"{DOMAIN}_{entry.entry_id}_daily_cache"
    cache_data = json.dumps(hass_storage[cache_key]["data"], default=str)
    for secret in (*SENTINELS, "oidc-sentinel", "KEYCLOAK_IDENTITY"):
        assert secret not in cache_data
    assert "meter_tag" in cache_data
    for key, raw_store in hass_storage.items():
        if "_daily_cache" in key:
            stored = json.dumps(raw_store.get("data", {}), default=str)
            for secret in SENTINELS:
                assert secret not in stored
        if "_login_throttle" in key:
            stored = json.dumps(raw_store.get("data", {}), default=str)
            for secret in SENTINELS:
                assert secret not in stored
        if "_session_data" in key:
            stored = json.dumps(raw_store.get("data", {}), default=str)
            assert "oidc-sentinel" not in stored
            assert "KEYCLOAK_IDENTITY" not in stored

    ours = "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith(("custom_components.better_tauron_elicznik", "aiohttp"))
    )
    for secret in (*SENTINELS, "oidc-sentinel", "KEYCLOAK_IDENTITY", COOKIE_NAME):
        assert secret not in ours


async def test_services_reject_old_dates_and_oversized_ids(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, _ = await _setup_integration(hass, monkeypatch)
    device = next(iter(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)))
    updater = AsyncMock(return_value=None)
    monkeypatch.setattr(
        "custom_components.better_tauron_elicznik.statistics.StatisticsUpdater.update_all", updater
    )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "download_statistics",
            {"device_id": device.id, "start_date": "2000-01-01"},
            blocking=True,
        )
    assert updater.await_count == 0
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "download_statistics",
            {"device_id": "x" * 513, "start_date": "2026-12-01"},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "clear_cache",
            {"device_id": "x" * 513},
            blocking=True,
        )
