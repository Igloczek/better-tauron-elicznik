"""Diagnostics redaction/side-effect-free and services tests."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr

import custom_components.better_tauron_elicznik as integration
from custom_components.better_tauron_elicznik import issues
from custom_components.better_tauron_elicznik.client import TauronClient
from custom_components.better_tauron_elicznik.const import DOMAIN
from custom_components.better_tauron_elicznik.diagnostics import async_get_config_entry_diagnostics
from custom_components.better_tauron_elicznik.models import (
    DataKind,
    DataSetBundle,
    Dataset,
    HourlyEntry,
    RawData,
    Reading,
)
from custom_components.better_tauron_elicznik.store import SessionStore
from custom_components.better_tauron_elicznik import statistics as stats_module
from tests.const import (
    COOKIE_NAME,
    COOKIE_VALUE,
    DEFAULT_OPTIONS,
    ENTRY_DATA,
    METER_ID,
    METER_NAME,
    PASSWORD,
    TARIFF,
    USERNAME,
)
from tests.harness import MockConfigEntry

pytestmark = pytest.mark.usefixtures("recorder_mock")
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


def make_raw_data() -> RawData:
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
        fetched_at=NOW,
    )


def make_entry(options: dict | None = None) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=METER_ID,
        data=dict(ENTRY_DATA),
        options={**DEFAULT_OPTIONS, **(options or {})},
        title="eLicznik Home",
    )


async def _setup(hass: HomeAssistant, monkeypatch, options: dict | None = None) -> tuple[MockConfigEntry, AsyncMock]:
    fetch = AsyncMock(return_value=make_raw_data())
    monkeypatch.setattr(TauronClient, "async_fetch", fetch)
    entry = make_entry(options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for _ in range(20):
        if entry.runtime_data.coordinator.last_update_success:
            break
        import asyncio

        await asyncio.sleep(0)
    assert await SessionStore(hass, entry.entry_id).async_load_cookies() is not None
    await SessionStore(hass, entry.entry_id).async_save_cookies({COOKIE_NAME: COOKIE_VALUE})
    return entry, fetch


async def test_diagnostics_are_redacted_and_do_not_fetch(hass: HomeAssistant, monkeypatch) -> None:
    entry, fetch = await _setup(hass, monkeypatch, {"show_generation_sensors": True})
    coordinator = entry.runtime_data.coordinator
    coordinator.health.record_endpoint("reading_consumption", 503, "text/html; charset=UTF-8", "maintenance_html")
    issues.async_set_issue(hass, entry.entry_id, issues.API_UNAVAILABLE, placeholders={"name": "Home"})
    calls_before = fetch.await_count
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert fetch.await_count == calls_before
    dumped = json.dumps(diagnostics)
    for secret in (USERNAME, PASSWORD, METER_ID, METER_NAME, COOKIE_VALUE, "eLicznik Home"):
        assert secret not in dumped
    assert diagnostics["integration"]["domain"] == DOMAIN
    assert diagnostics["tariff"] == TARIFF
    assert diagnostics["config_entry"]["options"]["show_generation_sensors"] is True
    assert diagnostics["health"]["endpoints"]["reading_consumption"] == {
        "status": 503,
        "content_type": "text/html",
        "signature": "maintenance_html",
    }
    assert "api_unavailable" in diagnostics["active_repairs"]
    assert diagnostics["data"]["consumption"]["daily"]["entries"] == 1


async def test_diagnostics_without_runtime_data_does_not_crash(hass: HomeAssistant) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["health"] is None
    assert diagnostics["data"] is None
    assert METER_ID not in json.dumps(diagnostics)


async def test_clear_cache_service_clears_memory_and_store(hass: HomeAssistant, monkeypatch) -> None:
    await integration.async_setup(hass, {})
    entry, _ = await _setup(hass, monkeypatch)
    device = next(iter(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)))
    client = entry.runtime_data.coordinator.client
    client.cache.add_day(
        DataKind.CONSUMPTION,
        "2026-12-20",
        Dataset(entries=[HourlyEntry("2026-12-20", 1, "1", 1.0)]),
    )
    assert client.cache_summary()["days"]["consumption"] > 0
    await hass.services.async_call(
        DOMAIN, "clear_cache", {"device_id": device.id}, blocking=True
    )
    assert client.cache_summary()["days"] == {"consumption": 0, "generation": 0}
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "clear_cache", {"device_id": "missing-device"}, blocking=True
        )


async def test_download_statistics_service_invokes_updater(hass: HomeAssistant, monkeypatch) -> None:
    await integration.async_setup(hass, {})
    entry, _ = await _setup(hass, monkeypatch)
    device = next(iter(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)))
    update_mock = AsyncMock(return_value=None)
    monkeypatch.setattr(stats_module.StatisticsUpdater, "update_all", update_mock)
    await hass.services.async_call(
        DOMAIN,
        "download_statistics",
        {"device_id": device.id, "start_date": "2026-12-01"},
        blocking=True,
    )
    assert update_mock.await_count == 1
    assert update_mock.await_args.kwargs["start_date"] == date(2026, 12, 1)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "download_statistics",
            {"device_id": device.id, "start_date": "2099-01-01"},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "download_statistics",
            {"device_id": "missing-device", "start_date": "2026-12-01"},
            blocking=True,
        )


async def test_download_statistics_refuses_when_conflict(hass: HomeAssistant, monkeypatch) -> None:
    await integration.async_setup(hass, {})
    entry, _ = await _setup(hass, monkeypatch)
    device = next(iter(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)))
    original = MockConfigEntry(domain="tauron_amiplus", data=dict(ENTRY_DATA), title="old")
    original.add_to_hass(hass)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "download_statistics",
            {"device_id": device.id, "start_date": "2026-12-01"},
            blocking=True,
        )
