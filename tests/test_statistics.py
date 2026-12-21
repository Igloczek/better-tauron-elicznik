"""External statistics compatibility, DST fold, continuity and conflict tests."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import UnitOfEnergy
from homeassistant.exceptions import HomeAssistantError

from custom_components.better_tauron_elicznik.const import (
    CONF_METER_ID,
    CONF_METER_NAME,
    CONF_SHOW_BALANCED,
    CONF_SHOW_GENERATION,
    CONF_TARIFF,
    DEFAULT_OPTIONS,
    DOMAIN,
    ORIGINAL_DOMAIN,
    STATISTICS_DOMAIN,
)
from custom_components.better_tauron_elicznik.models import (
    DataKind,
    DataSetBundle,
    Dataset,
    HealthState,
    HourlyEntry,
    RawData,
)
from custom_components.better_tauron_elicznik import statistics as stats_module
from custom_components.better_tauron_elicznik.statistics import StatisticsUpdater
from tests.const import ENTRY_DATA, METER_ID, METER_NAME, TARIFF
from tests.harness import MockConfigEntry

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class FakeClient:
    def __init__(self) -> None:
        self.health = HealthState()

    async def async_get_range(self, kind: DataKind, start, end) -> Dataset | None:
        return None


def entry(options: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        data=dict(ENTRY_DATA),
        options={**DEFAULT_OPTIONS, **(options or {})},
        title="eLicznik Home",
        entry_id="entry-stats",
    )


def make_dataset(date: str = "2026-12-20", count: int = 2, zone: str = "1", zone_names: dict | None = None) -> Dataset:
    return Dataset(
        entries=[
            HourlyEntry(date, hour + 1, zone, float(hour + 1)) for hour in range(count)
        ],
        zone_names=zone_names or {"1": "Cała doba"},
    )


def test_statistic_ids_and_names_are_upstream_compatible(monkeypatch) -> None:
    updater = StatisticsUpdater(
        None,  # type: ignore[arg-type]
        FakeClient(),
        entry({CONF_SHOW_GENERATION: True, CONF_SHOW_BALANCED: True}),
    )
    monkeypatch.setattr(updater, "get_last_stats_date", AsyncMock(return_value=None))

    import asyncio

    ids = asyncio.run(updater.prepare_stats_ids({"1": "T1", "2": "T2"}))
    assert set(ids) == {
        f"{STATISTICS_DOMAIN}:{METER_ID}_consumption",
        f"{STATISTICS_DOMAIN}:{METER_ID}_generation",
        f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_consumption",
        f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_generation",
        f"{STATISTICS_DOMAIN}:{METER_ID}_consumption_zone_1",
        f"{STATISTICS_DOMAIN}:{METER_ID}_consumption_zone_2",
        f"{STATISTICS_DOMAIN}:{METER_ID}_generation_zone_1",
        f"{STATISTICS_DOMAIN}:{METER_ID}_generation_zone_2",
        f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_consumption_zone_1",
        f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_consumption_zone_2",
        f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_generation_zone_1",
        f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_generation_zone_2",
    }
    consumption = ids[f"{STATISTICS_DOMAIN}:{METER_ID}_consumption"]
    assert consumption["name"] == f"Tauron AMIplus {METER_NAME} consumption"
    assert consumption["zone"] is None
    zone_stat = ids[f"{STATISTICS_DOMAIN}:{METER_ID}_consumption_zone_1"]
    assert zone_stat["zone"] == "1"
    assert zone_stat["data_source"] == "consumption"


async def test_get_times_folds_repeated_autumn_hour() -> None:
    entries = [
        HourlyEntry("2026-10-25", 1, "1", 0.1),
        HourlyEntry("2026-10-25", 2, "1", 0.2),
        HourlyEntry("2026-10-25", 3, "1", 0.3),
        HourlyEntry("2026-10-25", 3, "1", 0.4),
        HourlyEntry("2026-10-25", 4, "1", 0.5),
    ]
    times = StatisticsUpdater.get_times(entries)
    utc = [time.astimezone(timezone.utc) for time in times]
    assert len(set(utc)) == 5
    assert utc[2] == datetime(2026, 10, 25, 0, 0, tzinfo=timezone.utc)
    assert utc[3] == datetime(2026, 10, 25, 1, 0, tzinfo=timezone.utc)
    assert utc[4] == datetime(2026, 10, 25, 2, 0, tzinfo=timezone.utc)
    assert [b - a for a, b in zip(utc, utc[1:], strict=False)] == [timedelta(hours=1)] * 4


async def test_update_stats_writes_dst_distinct_rows_and_continues_sum(monkeypatch) -> None:
    calls: list[tuple[dict, list]] = []
    monkeypatch.setattr(
        stats_module,
        "async_add_external_statistics",
        lambda hass, metadata, rows: calls.append((metadata, rows)),
    )
    updater = StatisticsUpdater(None, FakeClient(), entry())  # type: ignore[arg-type]
    entries = [
        HourlyEntry("2026-10-25", 1, "1", 0.1),
        HourlyEntry("2026-10-25", 2, "1", 0.2),
        HourlyEntry("2026-10-25", 3, "1", 0.3),
        HourlyEntry("2026-10-25", 3, "1", 0.4),
        HourlyEntry("2026-10-25", 4, "1", 0.5),
    ]
    last_start = datetime(2026, 10, 24, 22, 0, tzinfo=timezone.utc)
    await updater.update_stats(
        f"{STATISTICS_DOMAIN}:{METER_ID}_consumption",
        "Tauron AMIplus Home consumption",
        10.0,
        last_start,
        None,
        entries,
    )
    assert len(calls) == 1
    metadata, rows = calls[0]
    assert metadata["statistic_id"] == f"{STATISTICS_DOMAIN}:{METER_ID}_consumption"
    assert metadata["source"] == STATISTICS_DOMAIN
    assert metadata["unit_of_measurement"] == UnitOfEnergy.KILO_WATT_HOUR
    assert metadata["has_sum"] is True
    assert len(rows) == 4
    assert [row["state"] for row in rows] == pytest.approx([0.2, 0.3, 0.4, 0.5])
    assert rows[-1]["sum"] == pytest.approx(11.4)
    assert len({row["start"].astimezone(timezone.utc) for row in rows}) == 4


async def test_update_all_skips_missing_generation_and_balanced_without_keyerror(
    monkeypatch,
) -> None:
    calls: list[tuple[dict, list]] = []
    monkeypatch.setattr(
        stats_module,
        "async_add_external_statistics",
        lambda hass, metadata, rows: calls.append((metadata, rows)),
    )
    updater = StatisticsUpdater(
        None,  # type: ignore[arg-type]
        FakeClient(),
        entry({CONF_SHOW_BALANCED: True}),
    )
    monkeypatch.setattr(updater, "get_last_stats_date", AsyncMock(return_value=NOW))
    monkeypatch.setattr(updater, "get_last_stats", AsyncMock(return_value={}))
    dataset = make_dataset(count=2)
    data = RawData(
        tariff=TARIFF,
        consumption=DataSetBundle(last_30_days_hourly=dataset),
        generation=DataSetBundle(),
        fetched_at=NOW,
    )
    await updater.update_all(data)
    assert len(calls) == 1
    assert calls[0][0]["statistic_id"] == f"{STATISTICS_DOMAIN}:{METER_ID}_consumption"


async def test_update_all_balanced_excludes_unpaired_hours(monkeypatch) -> None:
    calls: dict[str, list] = {}
    monkeypatch.setattr(
        stats_module,
        "async_add_external_statistics",
        lambda hass, metadata, rows: calls.__setitem__(metadata["statistic_id"], rows),
    )
    updater = StatisticsUpdater(
        None,  # type: ignore[arg-type]
        FakeClient(),
        entry({CONF_SHOW_BALANCED: True}),
    )
    monkeypatch.setattr(updater, "get_last_stats_date", AsyncMock(return_value=NOW))
    monkeypatch.setattr(updater, "get_last_stats", AsyncMock(return_value={}))
    consumption = Dataset(
        entries=[
            HourlyEntry("2026-12-20", 1, "1", 10.0),
            HourlyEntry("2026-12-20", 2, "1", 4.0),
            HourlyEntry("2026-12-20", 3, "1", 1.0),
        ],
        zone_names={"1": "Cała doba"},
    )
    generation = Dataset(
        entries=[
            HourlyEntry("2026-12-20", 1, "1", 3.0),
            HourlyEntry("2026-12-20", 2, "1", 6.0),
        ],
        zone_names={"1": "Cała doba"},
    )
    data = RawData(
        tariff=TARIFF,
        consumption=DataSetBundle(last_30_days_hourly=consumption),
        generation=DataSetBundle(last_30_days_hourly=generation),
        fetched_at=NOW,
    )
    await updater.update_all(data)
    assert updater.health is not None
    assert updater.health.unpaired_hours == 1
    assert calls[f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_consumption"] == [
        {"start": calls[f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_consumption"][0]["start"], "state": 7.0, "sum": 7.0},
        {"start": calls[f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_consumption"][1]["start"], "state": 0.0, "sum": 7.0},
    ]
    assert [row["state"] for row in calls[f"{STATISTICS_DOMAIN}:{METER_ID}_balanced_generation"]] == [0.0, 2.0]


async def test_update_all_continues_from_last_record(monkeypatch) -> None:
    calls: dict[str, list] = {}
    monkeypatch.setattr(
        stats_module,
        "async_add_external_statistics",
        lambda hass, metadata, rows: calls.__setitem__(metadata["statistic_id"], rows),
    )
    updater = StatisticsUpdater(None, FakeClient(), entry())  # type: ignore[arg-type]
    dataset = Dataset(
        entries=[
            HourlyEntry("2026-12-20", 1, "1", 1.0),
            HourlyEntry("2026-12-20", 2, "1", 2.0),
            HourlyEntry("2026-12-20", 3, "1", 3.0),
        ],
        zone_names={"1": "Cała doba"},
    )
    monkeypatch.setattr(updater, "get_last_stats_date", AsyncMock(return_value=NOW))
    prior_start = datetime(2026, 12, 19, 22, 0, tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(
        updater,
        "get_last_stats",
        AsyncMock(
            return_value={
                f"{STATISTICS_DOMAIN}:{METER_ID}_consumption": [
                    {"start": prior_start, "end": None, "state": 1.0, "sum": 50.0}
                ]
            }
        ),
    )
    data = RawData(
        tariff=TARIFF,
        consumption=DataSetBundle(last_30_days_hourly=dataset),
        generation=DataSetBundle(),
        fetched_at=NOW,
    )
    await updater.update_all(data)
    rows = calls[f"{STATISTICS_DOMAIN}:{METER_ID}_consumption"]
    assert [row["sum"] for row in rows] == [51.0, 53.0, 56.0]
    assert all(row["start"].astimezone(timezone.utc) > datetime(2026, 12, 19, 22, tzinfo=timezone.utc) for row in rows)


async def test_update_all_fetches_long_range_when_stale(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        stats_module,
        "async_add_external_statistics",
        lambda hass, metadata, rows: calls.append(metadata["statistic_id"]),
    )
    cl = FakeClient()
    ranges: list[tuple] = []

    async def get_range(kind, start, end):
        ranges.append((kind, start, end))
        return Dataset(entries=[HourlyEntry(end.isoformat(), 1, "1", 2.0)], zone_names={"1": "T"})

    cl.async_get_range = get_range  # type: ignore[method-assign]
    updater = StatisticsUpdater(None, cl, entry())  # type: ignore[arg-type]
    monkeypatch.setattr(updater, "get_last_stats_date", AsyncMock(return_value=None))
    monkeypatch.setattr(updater, "get_last_stats", AsyncMock(return_value={}))
    now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    updater._now = lambda: now
    data = RawData(
        tariff=TARIFF,
        consumption=DataSetBundle(last_30_days_hourly=make_dataset(count=1)),
        generation=DataSetBundle(),
        fetched_at=now,
    )
    await updater.update_all(data)
    assert ranges and ranges[0][1].year == 2025
    assert f"{STATISTICS_DOMAIN}:{METER_ID}_consumption" in calls


def _config_entry(
    domain: str, meter_id: str = METER_ID, *, disabled: bool = False, suffix: str = ""
) -> MockConfigEntry:
    data = {CONF_METER_ID: meter_id, CONF_METER_NAME: METER_NAME, CONF_TARIFF: TARIFF}
    entry = MockConfigEntry(
        domain=domain, data=data, title="eLicznik", entry_id=f"{domain}-{meter_id}{suffix}"
    )
    if disabled:
        from homeassistant.config_entries import ConfigEntryDisabler

        entry.disabled_by = ConfigEntryDisabler.USER
    return entry


async def test_statistics_conflict_detects_other_writers(hass) -> None:
    from homeassistant.config_entries import ConfigEntryDisabler

    own = _config_entry(DOMAIN, suffix="-own")
    own.add_to_hass(hass)
    assert StatisticsUpdater.statistics_conflict(hass, own) is None

    original = _config_entry(ORIGINAL_DOMAIN, suffix="-orig")
    original.add_to_hass(hass)
    assert StatisticsUpdater.statistics_conflict(hass, own) == "original_entry"
    original.disabled_by = ConfigEntryDisabler.USER
    assert StatisticsUpdater.statistics_conflict(hass, own) is None

    other_own = _config_entry(DOMAIN, suffix="-other")
    other_own.add_to_hass(hass)
    assert StatisticsUpdater.statistics_conflict(hass, own) == "another_entry"
    await hass.config_entries.async_remove(other_own.entry_id)

    hass.states.async_set("sensor.yaml", "1")
    block = SimpleNamespace(config={CONF_METER_ID: METER_ID})
    hass.data["better_tauron_elicznik_yaml_blocks"] = [block]
    assert StatisticsUpdater.statistics_conflict(hass, own) == "yaml_platform"


async def test_previous_record_shapes_and_errors(monkeypatch) -> None:
    updater = StatisticsUpdater(None, FakeClient(), entry())  # type: ignore[arg-type]
    first = HourlyEntry("2026-12-20", 1, "1", 1.0)

    def fake_get_instance(results):
        class Instance:
            async_add_executor_job = AsyncMock(return_value=results)

        return lambda hass: Instance()

    monkeypatch.setattr(stats_module, "get_instance", fake_get_instance({}))
    assert await updater._previous_record("stat", first) is None
    monkeypatch.setattr(stats_module, "get_instance", fake_get_instance([]))
    with pytest.raises(HomeAssistantError):
        await updater._previous_record("stat", first)
    monkeypatch.setattr(stats_module, "get_instance", fake_get_instance({"stat": "not-a-list"}))
    with pytest.raises(HomeAssistantError):
        await updater._previous_record("stat", first)
    monkeypatch.setattr(
        stats_module,
        "get_instance",
        fake_get_instance({"stat": ["bad", {"no_start": 1}, {"start": 2, "sum": 20.0}]}),
    )
    assert await updater._previous_record("stat", first) == {"start": 2, "sum": 20.0}
    monkeypatch.setattr(stats_module, "get_instance", fake_get_instance({"stat": ["bad", {"no_start": 1}]}))
    assert await updater._previous_record("stat", first) is None
    class Failing:
        async_add_executor_job = AsyncMock(side_effect=RuntimeError("boom"))
    monkeypatch.setattr(stats_module, "get_instance", lambda hass: Failing())
    with pytest.raises(HomeAssistantError):
        await updater._previous_record("stat", first)


async def test_manual_download_backfills_from_previous_sum(monkeypatch) -> None:
    rows: list[dict] = []
    monkeypatch.setattr(
        stats_module,
        "async_add_external_statistics",
        lambda hass, metadata, data: rows.extend(data),
    )
    cl = FakeClient()
    range_calls: list[tuple] = []

    async def get_range(kind, start, end):
        range_calls.append((kind, start, end))
        return Dataset(
            entries=[
                HourlyEntry("2026-12-01", 1, "1", 1.0),
                HourlyEntry("2026-12-20", 1, "1", 2.0),
            ],
            zone_names={"1": "T"},
        )

    cl.async_get_range = get_range  # type: ignore[method-assign]
    updater = StatisticsUpdater(None, cl, entry())  # type: ignore[arg-type]
    updater._now = lambda: NOW
    monkeypatch.setattr(updater, "get_last_stats_date", AsyncMock(return_value=NOW))
    previous = AsyncMock(return_value={"start": "prior", "sum": 50.0})
    monkeypatch.setattr(updater, "_previous_record", previous)
    monkeypatch.setattr(updater, "_latest_record", AsyncMock(side_effect=AssertionError("no latest anchor")))
    data = RawData(
        tariff=TARIFF,
        consumption=DataSetBundle(last_30_days_hourly=make_dataset(count=1)),
        generation=DataSetBundle(),
        fetched_at=NOW,
    )
    await updater.update_all(data, start_date=date(2026, 12, 1))
    assert range_calls and range_calls[0][1] == date(2026, 12, 1)
    assert previous.await_count == 1
    assert [row["state"] for row in rows] == [1.0, 2.0]
    assert [row["sum"] for row in rows] == [51.0, 53.0]
    assert rows[0]["start"].date().isoformat() == "2026-12-01"


async def test_manual_download_aborts_when_previous_record_query_fails(monkeypatch) -> None:
    updater = StatisticsUpdater(None, FakeClient(), entry())  # type: ignore[arg-type]
    updater._now = lambda: NOW
    monkeypatch.setattr(updater, "get_last_stats_date", AsyncMock(return_value=NOW))
    monkeypatch.setattr(
        updater,
        "_previous_record",
        AsyncMock(side_effect=HomeAssistantError("statistics_query_failed")),
    )
    update_stats = AsyncMock(return_value=None)
    monkeypatch.setattr(updater, "update_stats", update_stats)
    data = RawData(
        tariff=TARIFF,
        consumption=DataSetBundle(last_30_days_hourly=make_dataset(count=1)),
        generation=DataSetBundle(),
        fetched_at=NOW,
    )
    with pytest.raises(HomeAssistantError):
        await updater.update_all(data, start_date=date(2026, 12, 1))
    update_stats.assert_not_awaited()
