"""Shared options schema and options flow for Better Tauron eLicznik."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from typing import Any, cast

import voluptuous as vol
from homeassistant.config_entries import ConfigFlowResult, OptionsFlow
from homeassistant.helpers.selector import selector

from .const import (
    CONF_METER_NAME,
    CONF_SHOW_12_MONTHS,
    CONF_SHOW_BALANCED,
    CONF_SHOW_BALANCED_YEAR,
    CONF_SHOW_CONFIGURABLE,
    CONF_SHOW_CONFIGURABLE_DATE,
    CONF_SHOW_GENERATION,
    CONF_STORE_STATISTICS,
    DEFAULT_OPTIONS,
    MAX_METER_NAME_LENGTH,
    MAX_RANGE_DAYS,
)
from .dates import parse_date, today_warsaw


def validate_config_options(
    user_input: Mapping[str, Any], *, today: date | None = None
) -> dict[str, str]:
    errors: dict[str, str] = {}
    if user_input.get(CONF_SHOW_CONFIGURABLE, False):
        parsed = parse_date(user_input.get(CONF_SHOW_CONFIGURABLE_DATE))
        if parsed is None:
            errors[CONF_SHOW_CONFIGURABLE_DATE] = "missing_configurable_start_date"
        else:
            current = today or today_warsaw(datetime.now(timezone.utc))
            if parsed > current:
                errors[CONF_SHOW_CONFIGURABLE_DATE] = "future_start_date"
            elif parsed < current - timedelta(days=MAX_RANGE_DAYS):
                errors[CONF_SHOW_CONFIGURABLE_DATE] = "start_date_too_old"
    name = user_input.get(CONF_METER_NAME)
    if name is not None and len(str(name).strip()) > MAX_METER_NAME_LENGTH:
        errors[CONF_METER_NAME] = "invalid_name"
    return errors


def _date_value(value: Any) -> str | None:
    parsed = parse_date(value)
    if parsed is not None:
        return parsed.isoformat()
    if value is None or value == "":
        return None
    return str(value)


def normalize_config_options(
    user_input: Mapping[str, Any],
    current: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    options: dict[str, Any] = {**(current or {})}
    for key in (
        CONF_SHOW_GENERATION,
        CONF_SHOW_12_MONTHS,
        CONF_SHOW_BALANCED,
        CONF_SHOW_BALANCED_YEAR,
        CONF_SHOW_CONFIGURABLE,
        CONF_STORE_STATISTICS,
    ):
        if key in user_input:
            options[key] = bool(user_input[key])
        elif key not in options:
            options[key] = bool(DEFAULT_OPTIONS.get(key, False))
    date_value = _date_value(user_input.get(CONF_SHOW_CONFIGURABLE_DATE)) if CONF_SHOW_CONFIGURABLE_DATE in user_input else options.get(CONF_SHOW_CONFIGURABLE_DATE)
    options[CONF_SHOW_CONFIGURABLE_DATE] = date_value
    if CONF_METER_NAME in user_input:
        options.pop(CONF_METER_NAME, None)
    return options


def build_options_schema(
    values: Mapping[str, Any],
    *,
    include_meter_name: bool = False,
    meter_name_default: str | None = None,
) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if include_meter_name:
        fields[
            vol.Required(
                CONF_METER_NAME,
                default=values.get(CONF_METER_NAME, meter_name_default or ""),
            )
        ] = str
    fields[
        vol.Required(
            CONF_SHOW_GENERATION,
            default=bool(values.get(CONF_SHOW_GENERATION, False)),
        )
    ] = selector({"boolean": {}})
    fields[
        vol.Required(
            CONF_SHOW_12_MONTHS,
            default=bool(values.get(CONF_SHOW_12_MONTHS, False)),
        )
    ] = selector({"boolean": {}})
    fields[
        vol.Required(
            CONF_SHOW_BALANCED,
            default=bool(values.get(CONF_SHOW_BALANCED, False)),
        )
    ] = selector({"boolean": {}})
    fields[
        vol.Required(
            CONF_SHOW_BALANCED_YEAR,
            default=bool(values.get(CONF_SHOW_BALANCED_YEAR, False)),
        )
    ] = selector({"boolean": {}})
    fields[
        vol.Required(
            CONF_SHOW_CONFIGURABLE,
            default=bool(values.get(CONF_SHOW_CONFIGURABLE, False)),
        )
    ] = selector({"boolean": {}})
    raw_date = values.get(CONF_SHOW_CONFIGURABLE_DATE)
    parsed_date = parse_date(raw_date)
    if parsed_date is not None:
        fields[vol.Optional(CONF_SHOW_CONFIGURABLE_DATE, default=parsed_date.isoformat())] = selector(
            {"date": {}}
        )
    else:
        fields[vol.Optional(CONF_SHOW_CONFIGURABLE_DATE)] = selector({"date": {}})
    fields[
        vol.Required(
            CONF_STORE_STATISTICS,
            default=bool(values.get(CONF_STORE_STATISTICS, True)),
        )
    ] = selector({"boolean": {}})
    return vol.Schema(fields)


class TauronOptionsFlowHandler(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_config_options(user_input)
            if not errors:
                options = normalize_config_options(user_input, self.config_entry.options)
                return self.async_create_entry(title="", data=options)
        values = {**self.config_entry.options, **(user_input or {})}
        return self.async_show_form(
            step_id="init",
            data_schema=cast(Any, build_options_schema(values)),
            errors=errors,
        )
