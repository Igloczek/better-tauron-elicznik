"""Sensor platform for Better Tauron eLicznik."""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_SHOW_12_MONTHS,
    CONF_SHOW_BALANCED,
    CONF_SHOW_BALANCED_YEAR,
    CONF_SHOW_CONFIGURABLE,
    CONF_SHOW_CONFIGURABLE_DATE,
    CONF_SHOW_GENERATION,
    CONST_BALANCED,
    CONST_CONFIGURABLE,
    CONST_DAILY,
    CONST_GENERATION,
    CONST_LAST_12_MONTHS,
    CONST_MONTHLY,
    CONST_YEARLY,
    SENSOR_TYPES,
    TYPE_BALANCED_CONFIGURABLE,
    TYPE_BALANCED_DAILY,
    TYPE_BALANCED_LAST_12_MONTHS,
    TYPE_BALANCED_MONTHLY,
    TYPE_BALANCED_YEARLY,
    TYPE_CONSUMPTION_DAILY,
    TYPE_CONSUMPTION_READING,
    TYPE_GENERATION_DAILY,
    TYPE_GENERATION_READING,
)
from .dates import parse_date
from .entity import TauronEntity
from .models import Dataset, RawData
from .parsing import balanced_summary
from .types import TauronConfigEntry

BALANCED_SENSOR_TYPES = {
    TYPE_BALANCED_DAILY,
    TYPE_BALANCED_MONTHLY,
    TYPE_BALANCED_YEARLY,
    TYPE_BALANCED_CONFIGURABLE,
    TYPE_BALANCED_LAST_12_MONTHS,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TauronConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    options = entry.options
    sensor_types = dict(SENSOR_TYPES)
    if not options.get(CONF_SHOW_GENERATION, False):
        sensor_types = {
            key: value for key, value in sensor_types.items() if not key.startswith(CONST_GENERATION)
        }
    if not options.get(CONF_SHOW_BALANCED_YEAR, False):
        sensor_types.pop(TYPE_BALANCED_YEARLY, None)
    if not options.get(CONF_SHOW_BALANCED, False):
        sensor_types = {
            key: value
            for key, value in sensor_types.items()
            if not key.startswith(CONST_BALANCED) or key.endswith(CONST_YEARLY)
        }
    if not options.get(CONF_SHOW_12_MONTHS, False):
        sensor_types = {
            key: value for key, value in sensor_types.items() if not key.endswith(CONST_LAST_12_MONTHS)
        }
    show_configurable = bool(options.get(CONF_SHOW_CONFIGURABLE, False)) and parse_date(
        options.get(CONF_SHOW_CONFIGURABLE_DATE)
    ) is not None
    if not show_configurable:
        sensor_types = {
            key: value for key, value in sensor_types.items() if not key.endswith(CONST_CONFIGURABLE)
        }
    entities = [
        TauronSensor(coordinator, sensor_type, str(config["name"]), config["state_class"])
        for sensor_type, config in sensor_types.items()
    ]
    async_add_entities(entities, update_before_add=False)


class TauronSensor(TauronEntity):
    def _dataset_for_type(self, data: RawData, sensor_type: str) -> Dataset | None:
        generation = sensor_type.startswith(CONST_GENERATION)
        bundle = data.generation if generation else data.consumption
        if sensor_type.endswith(CONST_DAILY):
            return bundle.daily
        if sensor_type.endswith(CONST_MONTHLY):
            return bundle.monthly
        if sensor_type.endswith(CONST_YEARLY):
            return bundle.yearly
        if sensor_type.endswith(CONST_LAST_12_MONTHS):
            return bundle.last_12_months_hourly
        if sensor_type.endswith(CONST_CONFIGURABLE):
            return bundle.configurable_hourly
        return None

    def _balanced_pair(self, data: RawData, sensor_type: str) -> tuple[Dataset, Dataset] | None:
        if sensor_type == TYPE_BALANCED_DAILY:
            return data.balance_daily()
        if sensor_type == TYPE_BALANCED_MONTHLY:
            return data.balance_monthly()
        if sensor_type == TYPE_BALANCED_YEARLY:
            return data.balance_yearly()
        if sensor_type == TYPE_BALANCED_LAST_12_MONTHS:
            return data.balance_last_12_months_hourly()
        if sensor_type == TYPE_BALANCED_CONFIGURABLE:
            return data.balance_configurable_hourly()
        return None

    def _apply_coordinator_data(self) -> bool:
        data = self.coordinator.data
        if data is None:
            return False
        sensor_type = self._sensor_type
        raw_readings = {
            TYPE_CONSUMPTION_READING: data.consumption.reading,
            TYPE_GENERATION_READING: data.generation.reading,
        }
        if sensor_type in raw_readings:
            reading = raw_readings[sensor_type]
            if reading is None:
                return False
            self._value = reading.value
            self._params = reading.attributes()
            self._has_value = True
            return True
        if sensor_type in BALANCED_SENSOR_TYPES:
            pair = self._balanced_pair(data, sensor_type)
            if pair is None:
                return False
            summary = balanced_summary(pair[0], pair[1])
            self._value = summary.balance
            params: dict[str, Any] = {
                "sum_consumption": summary.sum_consumption,
                "sum_generation": summary.sum_generation,
                "data_range": summary.data_range,
                **summary.zones,
            }
            self._params = {key: value for key, value in params.items() if value is not None}
            self._has_value = True
            return True
        dataset = self._dataset_for_type(data, sensor_type)
        if dataset is None:
            return False
        self._value = dataset.total
        params = {"data_range": dataset.date_range, **dataset.zone_totals()}
        if sensor_type in (TYPE_CONSUMPTION_DAILY, TYPE_GENERATION_DAILY) and data.consumption.daily_date:
            daily_bundle = data.generation if sensor_type.startswith(CONST_GENERATION) else data.consumption
            if daily_bundle.daily_date:
                params["date"] = daily_bundle.daily_date
        self._params = {key: value for key, value in params.items() if value is not None}
        self._has_value = True
        return True
