"""Config flow for Better Tauron eLicznik (setup, import, reauth)."""
from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any, cast

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .auth import TauronAuth
from .const import (
    CONF_METER_ID,
    CONF_METER_NAME,
    CONF_TARIFF,
    DEFAULT_OPTIONS,
    DOMAIN,
    MAX_PASSWORD_LENGTH,
    MAX_TARIFF_LENGTH,
    MAX_USERNAME_LENGTH,
)
from .exceptions import (
    TauronApiUnavailable,
    TauronAuthError,
    TauronConnectionError,
    TauronError,
    TauronRateLimitError,
)
from .migration import (
    async_disable_original,
    async_load_original_yaml,
    entry_data_from_yaml,
    entry_data_meter_id,
    importable_original_entries,
    importable_yaml_blocks,
    infer_options_from_monitored,
    yaml_block_meter_id,
)
from .models import MeterInfo
from .options_flow import (
    TauronOptionsFlowHandler,
    build_options_schema,
    normalize_config_options,
    validate_config_options,
)
from .parsing import YamlBlock, bounded_meter_name, valid_meter_id

_LOGGER = logging.getLogger(__name__)
METER_FALLBACK_NAME = "eLicznik"


class TauronConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._auth: TauronAuth | None = None
        self._username: str | None = None
        self._password: str | None = None
        self._meters: list[MeterInfo] = []
        self._meter_id: str | None = None
        self._tariff: str | None = None
        self._meter_name_default: str = ""
        self._original: ConfigEntry | None = None
        self._yaml_block: YamlBlock | None = None

    async def _async_close_auth(self) -> None:
        if self._auth is not None:
            await self._auth.async_close()
            self._auth = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await async_load_original_yaml(self.hass)
        menu = []
        if importable_original_entries(self.hass):
            menu.append("import_original")
        if importable_yaml_blocks(self.hass):
            menu.append("import_yaml")
        menu.append("manual")
        return self.async_show_menu(step_id="user", menu_options=menu)

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            username = str(user_input.get(CONF_USERNAME, "")).strip()
            password = str(user_input.get(CONF_PASSWORD, ""))
            auth: TauronAuth | None = None
            try:
                if (
                    not username
                    or len(username) > MAX_USERNAME_LENGTH
                    or not password
                    or len(password) > MAX_PASSWORD_LENGTH
                ):
                    raise TauronAuthError("invalid_input")
                auth = TauronAuth(self.hass, username, password)
                meters = await auth.async_discover_meters()
            except TauronAuthError:
                errors = {"base": "invalid_auth"}
            except TauronRateLimitError:
                errors = {"base": "rate_limited"}
            except TauronApiUnavailable:
                errors = {"base": "maintenance"}
            except (TauronConnectionError, TauronError):
                errors = {"base": "cannot_connect"}
            else:
                if not meters:
                    errors = {"base": "no_meters"}
                else:
                    self._auth = auth
                    self._username = username
                    self._password = password
                    self._meters = meters
                    return await self.async_step_select_meter()
            if auth is not None:
                await auth.async_close()
        schema_fields: dict[Any, Any] = {
            vol.Required(
                CONF_USERNAME,
                default=(str(user_input.get(CONF_USERNAME, "")) if user_input else vol.UNDEFINED),
            ): str,
            vol.Required(CONF_PASSWORD): str,
        }
        return self.async_show_form(
            step_id="manual", data_schema=cast(Any, vol.Schema(schema_fields)), errors=errors
        )

    async def async_step_select_meter(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._meters or self._auth is None:
            return self.async_abort(reason="no_meters")
        errors: dict[str, str] = {}
        if user_input is not None:
            meter_id = valid_meter_id(user_input.get(CONF_METER_ID))
            selected = next((meter for meter in self._meters if meter.meter_id == meter_id), None)
            if meter_id is None or selected is None:
                errors[CONF_METER_ID] = "invalid_meter_id"
            else:
                try:
                    tariff = await self._auth.async_select_meter(meter_id)
                except TauronRateLimitError:
                    errors = {"base": "rate_limited"}
                except TauronApiUnavailable:
                    errors = {"base": "maintenance"}
                except TauronError:
                    errors = {"base": "cannot_connect"}
                else:
                    self._meter_id = meter_id
                    self._tariff = tariff
                    self._meter_name_default = selected.meter_name.split(" ")[0] or meter_id
                    return await self.async_step_config_options()
        options: list[Any] = [
            {"value": meter.meter_id, "label": f"({meter.meter_type}) {meter.meter_name}"}
            for meter in self._meters
        ]
        default_meter = (
            str(user_input.get(CONF_METER_ID, options[0]["value"]))
            if user_input and options
            else (options[0]["value"] if options else vol.UNDEFINED)
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_METER_ID, default=default_meter): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(step_id="select_meter", data_schema=cast(Any, schema), errors=errors)

    async def async_step_config_options(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._meter_id is None or self._tariff is None:
            return self.async_abort(reason="no_meters")
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_config_options(user_input)
            if not errors:
                meter_name = bounded_meter_name(
                    user_input.get(CONF_METER_NAME) or self._meter_name_default,
                    bounded_meter_name(self._meter_name_default, METER_FALLBACK_NAME),
                )
                await self.async_set_unique_id(self._meter_id)
                self._abort_if_unique_id_configured()
                options = normalize_config_options(user_input, DEFAULT_OPTIONS)
                data = {
                    CONF_USERNAME: self._username,
                    CONF_PASSWORD: self._password,
                    CONF_METER_ID: self._meter_id,
                    CONF_TARIFF: self._tariff,
                    CONF_METER_NAME: meter_name,
                }
                await self._async_close_auth()
                return self.async_create_entry(title=f"eLicznik {meter_name}", data=data, options=options)
        values = dict(user_input or {})
        values.setdefault(CONF_METER_NAME, self._meter_name_default)
        return self.async_show_form(
            step_id="config_options",
            data_schema=cast(
                Any,
                build_options_schema(
                    values, include_meter_name=True, meter_name_default=self._meter_name_default
                ),
            ),
            errors=errors,
        )

    async def async_step_import_original(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        originals = importable_original_entries(self.hass)
        if not originals:
            return self.async_abort(reason="no_original_entries")
        errors: dict[str, str] = {}
        if user_input is not None:
            original = next(
                (entry for entry in originals if entry.entry_id == user_input.get("original_entry")),
                None,
            )
            if original is None:
                errors["original_entry"] = "invalid_entry"
            else:
                self._original = original
                return await self.async_step_import_original_confirm()
        original_options: list[Any] = [
            {"value": entry.entry_id, "label": entry.title} for entry in originals
        ]
        schema = vol.Schema(
            {
                vol.Required("original_entry", default=originals[0].entry_id): SelectSelector(
                    SelectSelectorConfig(options=original_options, mode=SelectSelectorMode.LIST)
                )
            }
        )
        return self.async_show_form(step_id="import_original", data_schema=cast(Any, schema), errors=errors)

    async def async_step_import_original_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._original is None:
            return self.async_abort(reason="no_original_entries")
        if user_input is not None:
            return await self._async_import_original()
        return self.async_show_form(
            step_id="import_original_confirm",
            data_schema=cast(Any, vol.Schema({})),
            description_placeholders={"name": self._original.title},
        )

    async def async_step_integration_discovery(
        self, discovery_info: Mapping[str, Any]
    ) -> ConfigFlowResult:
        if "yaml_block" in discovery_info:
            blocks = importable_yaml_blocks(self.hass)
            yaml_meter_id = valid_meter_id(
                discovery_info.get("meter_id") or discovery_info["yaml_block"]
            )
            block = (
                next((item for item in blocks if yaml_block_meter_id(item) == yaml_meter_id), None)
                if yaml_meter_id is not None
                else None
            )
            if block is None:
                return self.async_abort(reason="no_original_entries")
            self._yaml_block = block
            await self.async_set_unique_id(yaml_meter_id)
            self._abort_if_unique_id_configured()
            return await self.async_step_import_yaml_confirm()
        original = self.hass.config_entries.async_get_entry(str(discovery_info.get("entry_id")))
        if original is None or original not in importable_original_entries(self.hass):
            return self.async_abort(reason="no_original_entries")
        meter_id = valid_meter_id(entry_data_meter_id(original))
        if meter_id is None:
            return self.async_abort(reason="no_original_entries")
        await self.async_set_unique_id(meter_id)
        self._abort_if_unique_id_configured()
        self._original = original
        return await self.async_step_import_original_confirm()

    async def _async_import_original(self) -> ConfigFlowResult:
        original = self._original
        if original is None or original not in importable_original_entries(self.hass):
            return self.async_abort(reason="already_configured")
        meter_id = valid_meter_id(entry_data_meter_id(original))
        if meter_id is None:
            return self.async_abort(reason="no_original_entries")
        username = str(original.data.get("username") or "")
        password = str(original.data.get("password") or "")
        if len(username) > MAX_USERNAME_LENGTH or len(password) > MAX_PASSWORD_LENGTH:
            return self.async_abort(reason="no_original_entries")
        await self.async_set_unique_id(meter_id, raise_on_progress=False)
        self._abort_if_unique_id_configured()
        meter_name = bounded_meter_name(
            original.data.get(CONF_METER_NAME) or meter_id, meter_id
        )
        tariff = str(original.data.get(CONF_TARIFF) or "unknown")[:MAX_TARIFF_LENGTH]
        data = {
            "username": username,
            "password": password,
            CONF_METER_ID: meter_id,
            CONF_METER_NAME: meter_name,
            CONF_TARIFF: tariff,
        }
        options = normalize_config_options(original.options, DEFAULT_OPTIONS)
        await async_disable_original(self.hass, original)
        return self.async_create_entry(
            title=original.title or f"eLicznik {data.get(CONF_METER_NAME, meter_id)}",
            data=data,
            options=options,
        )

    async def async_step_import_yaml(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        blocks = importable_yaml_blocks(self.hass)
        if not blocks:
            return self.async_abort(reason="no_original_entries")
        errors: dict[str, str] = {}
        if user_input is not None:
            meter_id = valid_meter_id(user_input.get(CONF_METER_ID))
            block = (
                next((item for item in blocks if yaml_block_meter_id(item) == meter_id), None)
                if meter_id is not None
                else None
            )
            if block is None:
                errors[CONF_METER_ID] = "invalid_meter_id"
            else:
                self._yaml_block = block
                return await self.async_step_import_yaml_confirm()
        yaml_options: list[Any] = [
            {
                "value": str(yaml_block_meter_id(block)),
                "label": f"{block.file}:{block.line}",
            }
            for block in blocks
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_METER_ID, default=yaml_block_meter_id(blocks[0])): SelectSelector(
                    SelectSelectorConfig(options=yaml_options, mode=SelectSelectorMode.LIST)
                )
            }
        )
        return self.async_show_form(step_id="import_yaml", data_schema=cast(Any, schema), errors=errors)

    async def async_step_import_yaml_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        block = self._yaml_block
        if block is None:
            return self.async_abort(reason="no_original_entries")
        if user_input is not None:
            return await self._async_import_yaml(block)
        return self.async_show_form(
            step_id="import_yaml_confirm",
            data_schema=cast(Any, vol.Schema({})),
            description_placeholders={
                "name": str(block.config.get(CONF_METER_NAME) or block.config.get("name") or "eLicznik"),
                "file": block.file,
                "line": block.line,
            },
        )

    async def _async_import_yaml(self, block: YamlBlock) -> ConfigFlowResult:
        meter_id = valid_meter_id(yaml_block_meter_id(block))
        if meter_id is None:
            return self.async_abort(reason="no_original_entries")
        data = entry_data_from_yaml(block)
        if (
            len(str(data.get("username") or "")) > MAX_USERNAME_LENGTH
            or len(str(data.get("password") or "")) > MAX_PASSWORD_LENGTH
        ):
            return self.async_abort(reason="no_original_entries")
        await self.async_set_unique_id(meter_id, raise_on_progress=False)
        self._abort_if_unique_id_configured()
        options = infer_options_from_monitored(block.config.get("monitored_variables", []))
        return self.async_create_entry(
            title=f"eLicznik {data.get(CONF_METER_NAME) or meter_id}",
            data=data,
            options=options,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        self._username = str(entry_data.get(CONF_USERNAME, ""))
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            username = str(user_input.get(CONF_USERNAME, entry.data.get(CONF_USERNAME, ""))).strip()
            password = str(user_input.get(CONF_PASSWORD, ""))
            auth: TauronAuth | None = None
            try:
                if (
                    not username
                    or len(username) > MAX_USERNAME_LENGTH
                    or not password
                    or len(password) > MAX_PASSWORD_LENGTH
                ):
                    raise TauronAuthError("invalid_input")
                auth = TauronAuth(self.hass, username, password)
                meters = await auth.async_discover_meters()
            except TauronAuthError:
                errors = {"base": "invalid_auth"}
            except TauronRateLimitError:
                errors = {"base": "rate_limited"}
            except TauronApiUnavailable:
                errors = {"base": "maintenance"}
            except TauronError:
                errors = {"base": "cannot_connect"}
            else:
                expected_meter = valid_meter_id(entry_data_meter_id(entry))
                if not meters or (
                    expected_meter is not None
                    and not any(meter.meter_id == expected_meter for meter in meters)
                ):
                    errors = {"base": "invalid_auth"}
                else:
                    await auth.async_close()
                    return self.async_update_reload_and_abort(
                        entry,
                        data={**entry.data, CONF_USERNAME: username, CONF_PASSWORD: password},
                    )
            if auth is not None:
                await auth.async_close()
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_USERNAME, default=str(entry.data.get(CONF_USERNAME, self._username or ""))
                ): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=cast(Any, schema),
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    @staticmethod
    def async_get_options_flow(config_entry: ConfigEntry) -> TauronOptionsFlowHandler:
        return TauronOptionsFlowHandler()
