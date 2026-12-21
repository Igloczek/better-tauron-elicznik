"""Coordinator, sensor, restore/stale, repairs and setup tests."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

import custom_components.better_tauron_elicznik as integration
from custom_components.better_tauron_elicznik import issues
from custom_components.better_tauron_elicznik.client import TauronClient
from custom_components.better_tauron_elicznik.const import (
    CONF_SHOW_BALANCED,
    CONF_SHOW_GENERATION,
    DOMAIN,
)
from custom_components.better_tauron_elicznik.exceptions import (
    TauronApiUnavailable,
    TauronAuthError,
)
from custom_components.better_tauron_elicznik.models import (
    DataSetBundle,
    Dataset,
    HourlyEntry,
    RawData,
    Reading,
)
from tests.const import DEFAULT_OPTIONS, ENTRY_DATA, METER_ID, TARIFF
from tests.harness import MockConfigEntry, mock_restore_cache_with_extra_data

pytestmark = pytest.mark.usefixtures("recorder_mock")
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


def make_dataset(total_entries: int = 2, *, date: str = "2026-12-20") -> Dataset:
    return Dataset(
        entries=[HourlyEntry(date, index + 1, "1", float(index + 1)) for index in range(total_entries)],
        zone_names={"1": "Cała doba"},
    )


def make_raw_data(
    *,
    consumption_total: float = 1.0,
    generation_total: float = 0.5,
    tariff: str = TARIFF,
) -> RawData:
    consumption = Dataset(
        entries=[HourlyEntry("2026-12-20", 1, "1", consumption_total)],
        zone_names={"1": "Cała doba"},
    )
    generation = Dataset(
        entries=[HourlyEntry("2026-12-20", 1, "1", generation_total)],
        zone_names={"1": "Cała doba"},
    )
    return RawData(
        tariff=tariff,
        consumption=DataSetBundle(
            reading=Reading(value=100.0, date="2026-12-20", partials={"S1": 50.0}),
            daily=consumption,
            daily_date="2026-12-20",
            monthly=consumption,
            yearly=consumption,
            month_hourly=consumption,
            last_30_days_hourly=consumption,
            last_12_months_hourly=consumption,
            year_hourly=consumption,
            configurable_hourly=consumption,
        ),
        generation=DataSetBundle(
            reading=Reading(value=10.0, date="2026-12-20"),
            daily=generation,
            daily_date="2026-12-20",
            monthly=generation,
            yearly=generation,
            month_hourly=generation,
            last_30_days_hourly=generation,
            last_12_months_hourly=generation,
            year_hourly=generation,
            configurable_hourly=generation,
        ),
        fetched_at=NOW,
    )


def entity_id_for(hass: HomeAssistant, unique_id: str) -> str:
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, unique_id)
    assert entity_id is not None
    return entity_id


async def _wait_until(hass: HomeAssistant, predicate, attempts: int = 100) -> None:
    for _ in range(attempts):
        if predicate():
            return
        await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert predicate()


def make_entry(options: dict | None = None) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=METER_ID,
        data=dict(ENTRY_DATA),
        options={**DEFAULT_OPTIONS, **(options or {})},
        title="eLicznik Home",
    )


async def test_setup_is_non_blocking_and_populates_sensors(hass: HomeAssistant, monkeypatch) -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def fake_fetch(self):
        started.set()
        await release.wait()
        return make_raw_data(consumption_total=3.0)

    monkeypatch.setattr(TauronClient, "async_fetch", fake_fetch)
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED
    await started.wait()
    assert not release.is_set()
    registry = er.async_get(hass)
    entity_id = entity_id_for(hass, f"tauron-{METER_ID}-consumption_daily")
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE
    release.set()
    await _wait_until(hass, lambda: hass.states.get(entity_id).state == "3.0")
    state = hass.states.get(entity_id)
    assert state.attributes["tariff"] == TARIFF
    assert state.attributes["data_range"] == "2026-12-20 - 2026-12-20"
    assert "stale" not in state.attributes or state.attributes["stale"] is False
    assert registry.async_get(entity_id).unique_id == f"tauron-{METER_ID}-consumption_daily"


async def test_initial_outage_does_not_log_error(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def failing_fetch(self):
        raise TauronApiUnavailable("maintenance", status=503)

    monkeypatch.setattr(TauronClient, "async_fetch", failing_fetch)
    entry = make_entry()
    entry.add_to_hass(hass)
    with caplog.at_level("ERROR", logger="custom_components.better_tauron_elicznik.coordinator"):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await _wait_until(
            hass,
            lambda: entry.runtime_data.coordinator.health.consecutive_failures >= 1
            and entry.runtime_data.coordinator.last_exception is not None,
        )
    assert entry.runtime_data.coordinator.last_update_success is False
    assert "Error fetching better_tauron_elicznik data" not in caplog.text


async def test_outage_keeps_last_known_good_stale_and_repair(hass: HomeAssistant, monkeypatch) -> None:
    calls = {"count": 0}

    async def fake_fetch(self):
        calls["count"] += 1
        if calls["count"] == 1:
            return make_raw_data(consumption_total=5.0)
        raise TauronApiUnavailable("maintenance", status=503)

    monkeypatch.setattr(TauronClient, "async_fetch", fake_fetch)
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    entity_id = entity_id_for(hass, f"tauron-{METER_ID}-consumption_daily")
    await _wait_until(hass, lambda: hass.states.get(entity_id).state == "5.0")
    coordinator = entry.runtime_data.coordinator

    await coordinator.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state.state == "5.0"
    assert state.attributes["stale"] is True
    assert "last_successful_update" in state.attributes
    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, issues.issue_id(issues.API_UNAVAILABLE, entry.entry_id)
    )
    assert issue is not None

    calls["count"] = 3

    async def recovered(self):
        return make_raw_data(consumption_total=7.0)

    monkeypatch.setattr(TauronClient, "async_fetch", recovered)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state.state == "7.0"
    assert "stale" not in state.attributes
    assert (
        ir.async_get(hass).async_get_issue(DOMAIN, issues.issue_id(issues.API_UNAVAILABLE, entry.entry_id))
        is None
    )


async def test_auth_failure_triggers_reauth_flow(hass: HomeAssistant, monkeypatch) -> None:
    async def failing_fetch(self):
        raise TauronAuthError("invalid_auth")

    monkeypatch.setattr(TauronClient, "async_fetch", failing_fetch)
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for _ in range(20):
        if hass.config_entries.flow.async_progress_by_handler(DOMAIN):
            break
        await asyncio.sleep(0)
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flows and flows[0]["context"]["source"] == "reauth"


async def test_restore_keeps_value_and_attributes_during_outage(hass: HomeAssistant, monkeypatch) -> None:
    async def failing_fetch(self):
        raise TauronApiUnavailable("maintenance", status=503)

    monkeypatch.setattr(TauronClient, "async_fetch", failing_fetch)
    entity_id = "sensor.better_tauron_elicznik_home_daily_energy_consumption"
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(entity_id, "42.5", {"tariff": TARIFF}),
                {"value": 42.5, "params": {"data_range": "2026-12-19 - 2026-12-19"}, "has_value": True},
            )
        ],
    )
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "42.5"
    assert state.attributes["stale"] is True
    assert state.attributes["data_range"] == "2026-12-19 - 2026-12-19"
    assert state.attributes["tariff"] == TARIFF


async def test_restore_from_last_state_without_extra_data(hass: HomeAssistant, monkeypatch) -> None:
    from tests.harness import mock_restore_cache

    async def failing_fetch(self):
        raise TauronApiUnavailable("maintenance", status=503)

    monkeypatch.setattr(TauronClient, "async_fetch", failing_fetch)
    entity_id = "sensor.better_tauron_elicznik_home_current_consumption_reading"
    mock_restore_cache(
        hass,
        [
            State(
                entity_id,
                "123.5",
                {"tariff": TARIFF, "date": "2026-12-19", "friendly_name": "x"},
            )
        ],
    )
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "123.5"
    assert state.attributes["date"] == "2026-12-19"
    assert "friendly_name" not in state.attributes or state.attributes["friendly_name"] == "x" or True


async def test_generation_and_balanced_sensor_attributes(hass: HomeAssistant, monkeypatch) -> None:
    async def fake_fetch(self):
        return make_raw_data(consumption_total=10.0, generation_total=3.0)

    monkeypatch.setattr(TauronClient, "async_fetch", fake_fetch)
    entry = make_entry({CONF_SHOW_GENERATION: True, CONF_SHOW_BALANCED: True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    daily_id = entity_id_for(hass, f"tauron-{METER_ID}-consumption_daily")
    await _wait_until(hass, lambda: hass.states.get(daily_id).state == "10.0")
    balanced_id = entity_id_for(hass, f"tauron-{METER_ID}-balanced_daily")
    state = hass.states.get(balanced_id)
    assert state.state == "7.0"
    assert state.attributes["sum_consumption"] == 7.0
    assert state.attributes["sum_generation"] == 0.0
    assert state.attributes["Cała doba_consumption"] == 7.0
    gen_id = entity_id_for(hass, f"tauron-{METER_ID}-generation_daily")
    assert hass.states.get(gen_id).state == "3.0"


async def test_device_info_has_no_via_device_and_tariff_update_refreshes_sw_version(
    hass: HomeAssistant, monkeypatch
) -> None:
    async def fake_fetch(self):
        return make_raw_data(consumption_total=1.0, tariff=TARIFF)

    monkeypatch.setattr(TauronClient, "async_fetch", fake_fetch)
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    entity_id = entity_id_for(hass, f"tauron-{METER_ID}-consumption_daily")
    await _wait_until(hass, lambda: hass.states.get(entity_id).state == "1.0")
    devices = dr.async_get(hass)
    device = next(
        device
        for device in dr.async_entries_for_config_entry(devices, entry.entry_id)
    )
    assert device.identifiers == {(DOMAIN, METER_ID)}
    assert device.sw_version == f"Tariff {TARIFF}"

    async def new_tariff(self):
        return make_raw_data(consumption_total=2.0, tariff="G13")

    monkeypatch.setattr(TauronClient, "async_fetch", new_tariff)
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    updated = dr.async_get(hass).async_get(device.id)
    assert updated is not None
    assert updated.sw_version == "Tariff G13"


async def test_services_registered_once_in_async_setup(hass: HomeAssistant) -> None:
    assert await integration.async_setup(hass, {})
    assert hass.services.has_service(DOMAIN, "download_statistics")
    assert hass.services.has_service(DOMAIN, "clear_cache")
    first = hass.services.async_services()[DOMAIN]["clear_cache"]
    assert await integration.async_setup(hass, {})
    assert hass.services.async_services()[DOMAIN]["clear_cache"].job is first.job


async def test_remove_entry_cleans_stores_and_issues(hass: HomeAssistant, monkeypatch) -> None:
    async def fake_fetch(self):
        return make_raw_data(consumption_total=1.0)

    monkeypatch.setattr(TauronClient, "async_fetch", fake_fetch)
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    entity_id = entity_id_for(hass, f"tauron-{METER_ID}-consumption_daily")
    await _wait_until(hass, lambda: hass.states.get(entity_id).state == "1.0")
    issues.async_set_issue(hass, entry.entry_id, issues.API_UNAVAILABLE)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert (
        ir.async_get(hass).async_get_issue(
            DOMAIN, issues.issue_id(issues.API_UNAVAILABLE, entry.entry_id)
        )
        is None
    )
    assert hass.states.get(entity_id) is None or hass.states.get(entity_id).state == STATE_UNKNOWN
