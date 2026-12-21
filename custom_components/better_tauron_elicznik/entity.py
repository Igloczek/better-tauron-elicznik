"""Base sensor entity with restore/last-known-good support for Better Tauron eLicznik."""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .coordinator import TauronCoordinator

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfEnergy
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_METER_ID, CONF_METER_NAME, CONST_URL_SERVICE, DEFAULT_NAME, DOMAIN

_LOGGER = logging.getLogger(__name__)
_RESTORE_ATTR_KEYS = {"date", "data_range", "sum_consumption", "sum_generation"}


class TauronStoredExtraData(ExtraStoredData):
    def __init__(
        self,
        value: float | None,
        params: dict[str, Any],
        has_value: bool,
        stale_since: str | None = None,
    ) -> None:
        self.value = value
        self.params = dict(params)
        self.has_value = has_value
        self.stale_since = stale_since

    def as_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "params": self.params,
            "has_value": self.has_value,
            "stale_since": self.stale_since,
        }


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _allowed_restore_attrs(attrs: dict[str, Any]) -> dict[str, Any]:
    restored: dict[str, Any] = {}
    for key, value in attrs.items():
        if not isinstance(key, str) or len(key) > 128:
            continue
        if key in ("date", "data_range"):
            if isinstance(value, str) and len(value) <= 64:
                restored[key] = value
        elif key in ("sum_consumption", "sum_generation") or key.endswith(("_consumption", "_generation")):
            if (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(float(value))
            ):
                restored[key] = value
    return restored


class TauronEntity(CoordinatorEntity["TauronCoordinator"], SensorEntity, RestoreEntity):
    """Device-backed sensor base with restored/stale last-known-good values."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_icon = "mdi:counter"

    def __init__(self, coordinator: "TauronCoordinator", sensor_type: str, name: str, state_class: Any) -> None:
        super().__init__(coordinator)
        self._sensor_type = sensor_type
        self._entry = coordinator.entry
        self._meter_id = str(self._entry.data.get(CONF_METER_ID) or "")
        self._meter_name = str(self._entry.data.get(CONF_METER_NAME) or self._entry.title)
        self._attr_name = f"{DEFAULT_NAME} {self._meter_name} {name}"
        self._attr_state_class = state_class
        self._value: float | None = None
        self._params: dict[str, Any] = {}
        self._has_value = False
        self._stale = False
        self._stale_since: str | None = None

    @property
    def unique_id(self) -> str:
        return f"tauron-{self._meter_id}-{self._sensor_type.lower()}"

    @property
    def device_info(self) -> DeviceInfo:
        tariff = self.coordinator.current_tariff
        return DeviceInfo(
            identifiers={(DOMAIN, self._meter_id)},
            name=f"{DEFAULT_NAME} {self._meter_name}",
            manufacturer="TAURON",
            model=self._meter_id,
            sw_version=f"Tariff {tariff}",
            configuration_url=CONST_URL_SERVICE,
        )

    @property
    def native_value(self) -> float | None:
        return self._value

    @property
    def available(self) -> bool:
        return self._has_value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {
            "tariff": self.coordinator.current_tariff,
            **self._params,
        }
        if self._stale:
            attrs["stale"] = True
            if self._stale_since:
                attrs["stale_since"] = self._stale_since
            last_success = self.coordinator.health.last_success_at
            if last_success is not None:
                attrs["last_successful_update"] = last_success.isoformat()
        return attrs

    @property
    def extra_restore_state_data(self) -> ExtraStoredData | None:
        if not self._has_value:
            return None
        return TauronStoredExtraData(self._value, self._params, True, self._stale_since)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        await self._async_restore_last_known_good()
        if self.coordinator.data is not None:
            try:
                if self._apply_coordinator_data():
                    self._stale = False
                    self._stale_since = None
            except Exception:
                _LOGGER.debug("Could not apply cached coordinator data (%s)", type(self).__name__)
        self.async_write_ha_state()

    async def _async_restore_last_known_good(self) -> None:
        extra = await self.async_get_last_extra_data()
        data = extra.as_dict() if extra is not None else None
        if (
            isinstance(data, dict)
            and data.get("has_value")
            and data.get("value") is not None
        ):
            try:
                parsed_value = float(data["value"])
                self._value = parsed_value if math.isfinite(parsed_value) else None
            except (TypeError, ValueError):
                self._value = None
            if self._value is not None:
                self._params = _allowed_restore_attrs(dict(data.get("params") or {}))
                self._has_value = True
                self._stale = True
                restored_since = data.get("stale_since")
                self._stale_since = (
                    restored_since
                    if isinstance(restored_since, str) and restored_since
                    else _utcnow_iso()
                )
                return
        last_state = await self.async_get_last_state()
        if last_state is None or last_state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return
        try:
            value = float(last_state.state)
        except (TypeError, ValueError):
            return
        if not math.isfinite(value):
            return
        self._value = value
        self._params = _allowed_restore_attrs(dict(last_state.attributes))
        self._has_value = True
        self._stale = True
        self._stale_since = _utcnow_iso()

    @callback
    def _handle_coordinator_update(self) -> None:
        try:
            applied = self._apply_coordinator_data()
        except Exception:
            _LOGGER.debug("Entity update failed (%s)", type(self).__name__)
            applied = False
        if applied and self.coordinator.last_update_success:
            self._stale = False
            self._stale_since = None
        elif self._has_value:
            self._stale = True
            if self._stale_since is None:
                self._stale_since = _utcnow_iso()
        self.async_write_ha_state()

    def _apply_coordinator_data(self) -> bool:
        raise NotImplementedError
