"""Services for Better Tauron eLicznik."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any, cast

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, MAX_RANGE_DAYS
from .dates import today_warsaw
from .exceptions import TauronError
from .statistics import StatisticsUpdater

_LOGGER = logging.getLogger(__name__)
SERVICE_DOWNLOAD_STATISTICS = "download_statistics"
SERVICE_CLEAR_CACHE = "clear_cache"

DOWNLOAD_SCHEMA = vol.Schema(
    {
        vol.Required("device_id"): cv.string,
        vol.Required("start_date"): cv.date,
    }
)
CLEAR_CACHE_SCHEMA = vol.Schema({vol.Required("device_id"): cv.string})


def _entry_for_device(hass: HomeAssistant, device_id: Any) -> ConfigEntry:
    if not isinstance(device_id, str) or not device_id or len(device_id) > 512:
        raise ServiceValidationError("Invalid device")
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        raise ServiceValidationError("Unknown device")
    unloaded = False
    for entry_id in device.config_entries:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is not None and entry.domain == DOMAIN:
            if entry.state is ConfigEntryState.LOADED:
                return entry
            unloaded = True
    if unloaded:
        raise ServiceValidationError("The Better Tauron eLicznik entry is not loaded")
    raise ServiceValidationError("The device is not configured by Better Tauron eLicznik")


async def async_handle_download_statistics(hass: HomeAssistant, call: ServiceCall) -> None:
    entry = _entry_for_device(hass, call.data.get("device_id"))
    start_date = call.data.get("start_date")
    if isinstance(start_date, datetime):
        start_date = start_date.date()
    elif isinstance(start_date, str):
        try:
            start_date = date.fromisoformat(start_date)
        except ValueError as err:
            raise ServiceValidationError("Invalid start date") from err
    if not isinstance(start_date, date):
        raise ServiceValidationError("Invalid start date")
    today = today_warsaw(datetime.now().astimezone())
    if start_date > today:
        raise ServiceValidationError("Start date is in the future")
    if start_date < today - timedelta(days=MAX_RANGE_DAYS):
        raise ServiceValidationError("Start date is too old")
    try:
        await StatisticsUpdater.manually_update(hass, entry, start_date)
    except HomeAssistantError:
        raise
    except TauronError as err:
        raise HomeAssistantError(f"Downloading statistics failed: {err.reason}") from err


async def async_handle_clear_cache(hass: HomeAssistant, call: ServiceCall) -> None:
    entry = _entry_for_device(hass, call.data.get("device_id"))
    runtime = entry.runtime_data
    await runtime.coordinator.client.async_clear_cache()


def async_register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_DOWNLOAD_STATISTICS) and hass.services.has_service(
        DOMAIN, SERVICE_CLEAR_CACHE
    ):
        return
    async def _handle_download(call: ServiceCall) -> None:
        await async_handle_download_statistics(hass, call)

    async def _handle_clear(call: ServiceCall) -> None:
        await async_handle_clear_cache(hass, call)

    if not hass.services.has_service(DOMAIN, SERVICE_DOWNLOAD_STATISTICS):
        hass.services.async_register(
            DOMAIN,
            SERVICE_DOWNLOAD_STATISTICS,
            _handle_download,
            schema=cast(Any, DOWNLOAD_SCHEMA),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_CLEAR_CACHE):
        hass.services.async_register(
            DOMAIN,
            SERVICE_CLEAR_CACHE,
            _handle_clear,
            schema=cast(Any, CLEAR_CACHE_SCHEMA),
        )


def async_unregister_services(hass: HomeAssistant) -> None:
    for service in (SERVICE_DOWNLOAD_STATISTICS, SERVICE_CLEAR_CACHE):
        if hass.services.has_service(DOMAIN, service):
            hass.services.async_remove(DOMAIN, service)
