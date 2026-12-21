"""Config, options, reauth, discovery and import flow tests."""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.better_tauron_elicznik import config_flow as flow_module
from custom_components.better_tauron_elicznik.const import (
    CONF_METER_ID,
    CONF_METER_NAME,
    CONF_SHOW_GENERATION,
    CONF_STORE_STATISTICS,
    CONF_TARIFF,
    DATA_YAML_BLOCKS,
    DOMAIN,
    ORIGINAL_DOMAIN,
)
from custom_components.better_tauron_elicznik.exceptions import (
    TauronApiUnavailable,
    TauronAuthError,
    TauronConnectionError,
    TauronRateLimitError,
)
from custom_components.better_tauron_elicznik.models import MeterInfo
from custom_components.better_tauron_elicznik.parsing import YamlBlock
from tests.const import (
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


@pytest.fixture(autouse=True)
def mock_entry_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    import custom_components.better_tauron_elicznik as integration

    monkeypatch.setattr(integration, "async_setup_entry", AsyncMock(return_value=True))
    monkeypatch.setattr(integration, "async_unload_entry", AsyncMock(return_value=True))


class AuthFactory:
    def __init__(self) -> None:
        self.discover_error: Exception | None = None
        self.select_error: Exception | None = None
        self.meters = [MeterInfo(METER_ID, "Home meter", "G"), MeterInfo("3333_4444", "Business", "WO")]
        self.tariff = TARIFF
        self.instances: list[Any] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        factory = self

        class FakeTauronAuth:
            def __init__(self, hass: Any, username: str, password: str) -> None:
                self.hass = hass
                self.username = username
                self.password = password
                self.closed = False
                factory.instances.append(self)

            async def async_discover_meters(self) -> list[MeterInfo]:
                if factory.discover_error is not None:
                    raise factory.discover_error
                return list(factory.meters)

            async def async_select_meter(self, meter_id: str) -> str:
                if factory.select_error is not None:
                    raise factory.select_error
                return factory.tariff

            async def async_close(self) -> None:
                self.closed = True

        monkeypatch.setattr(flow_module, "TauronAuth", FakeTauronAuth)


@pytest.fixture
def auth(monkeypatch: pytest.MonkeyPatch) -> AuthFactory:
    factory = AuthFactory()
    factory.install(monkeypatch)
    return factory


async def _start_manual(hass: HomeAssistant) -> dict:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    assert "manual" in result["menu_options"]
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "manual"})


async def _through_manual_to_options(hass: HomeAssistant) -> dict:
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": USERNAME, "password": PASSWORD}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "select_meter"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_METER_ID: METER_ID}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "config_options"
    return result


async def test_manual_setup_creates_entry_with_upstream_keys(hass: HomeAssistant, auth: AuthFactory) -> None:
    result = await _through_manual_to_options(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_METER_NAME: METER_NAME,
            CONF_SHOW_GENERATION: True,
            "show_12_months_sensors": False,
            "show_balanced_sensors": False,
            "show_balanced_year_sensors": False,
            "show_configurable_sensors": False,
            "store_statistics": True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.title == f"eLicznik {METER_NAME}"
    assert entry.unique_id == METER_ID
    assert dict(entry.data) == {
        CONF_METER_ID: METER_ID,
        CONF_METER_NAME: METER_NAME,
        CONF_TARIFF: TARIFF,
        "username": USERNAME,
        "password": PASSWORD,
    }
    assert entry.options[CONF_SHOW_GENERATION] is True
    assert entry.options[CONF_STORE_STATISTICS] is True
    assert auth.instances and auth.instances[-1].closed is True


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (TauronAuthError(), "invalid_auth"),
        (TauronRateLimitError(), "rate_limited"),
        (TauronApiUnavailable(), "maintenance"),
        (TauronConnectionError(), "cannot_connect"),
    ],
)
async def test_manual_login_errors_are_translated_keys(
    hass: HomeAssistant, auth: AuthFactory, error: Exception, key: str
) -> None:
    auth.discover_error = error
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": USERNAME, "password": PASSWORD}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"
    assert result["errors"] == {"base": key}


async def test_manual_no_meters_and_recover_after_error(hass: HomeAssistant, auth: AuthFactory) -> None:
    auth.meters = []
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": USERNAME, "password": PASSWORD}
    )
    assert result["errors"] == {"base": "no_meters"}
    auth.meters = [MeterInfo(METER_ID, "Home", "G")]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": USERNAME, "password": PASSWORD}
    )
    assert result["step_id"] == "select_meter"


async def test_select_meter_validation_and_errors(hass: HomeAssistant, auth: AuthFactory) -> None:
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": USERNAME, "password": PASSWORD}
    )
    assert result["step_id"] == "select_meter"
    auth.select_error = TauronApiUnavailable()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_METER_ID: "3333_4444"}
    )
    assert result["errors"] == {"base": "maintenance"}
    auth.select_error = TauronRateLimitError()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_METER_ID: "3333_4444"}
    )
    assert result["errors"] == {"base": "rate_limited"}
    auth.select_error = TauronConnectionError()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_METER_ID: "3333_4444"}
    )
    assert result["errors"] == {"base": "cannot_connect"}
    auth.select_error = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_METER_ID: "3333_4444"}
    )
    assert result["step_id"] == "config_options"


async def test_config_options_requires_date_for_configurable(hass: HomeAssistant, auth: AuthFactory) -> None:
    result = await _through_manual_to_options(hass)
    payload = {
        CONF_METER_NAME: METER_NAME,
        CONF_SHOW_GENERATION: False,
        "show_12_months_sensors": False,
        "show_balanced_sensors": False,
        "show_balanced_year_sensors": False,
        "show_configurable_sensors": True,
        "store_statistics": False,
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], payload)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"show_configurable_sensors_date": "missing_configurable_start_date"}
    payload["show_configurable_sensors_date"] = "2026-01-01"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], payload)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].options["show_configurable_sensors_date"] == "2026-01-01"


async def test_duplicate_meter_aborts(hass: HomeAssistant, auth: AuthFactory) -> None:
    existing = MockConfigEntry(domain=DOMAIN, unique_id=METER_ID, data=dict(ENTRY_DATA), options=dict(DEFAULT_OPTIONS))
    existing.add_to_hass(hass)
    result = await _through_manual_to_options(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_METER_NAME: METER_NAME,
            CONF_SHOW_GENERATION: False,
            "show_12_months_sensors": False,
            "show_balanced_sensors": False,
            "show_balanced_year_sensors": False,
            "show_configurable_sensors": False,
            "store_statistics": False,
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_updates_existing_entry_not_a_new_one(hass: HomeAssistant, auth: AuthFactory) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=METER_ID,
        data=dict(ENTRY_DATA),
        options={**DEFAULT_OPTIONS, CONF_SHOW_GENERATION: True},
        title="eLicznik Home",
    )
    entry.add_to_hass(hass)
    entry.async_start_reauth(hass)
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert len(flows) == 1
    flow_id = flows[0]["flow_id"]
    result = await hass.config_entries.flow.async_configure(
        flow_id, {"username": USERNAME, "password": "new-password"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].data["password"] == "new-password"
    assert entries[0].data[CONF_METER_NAME] == METER_NAME
    assert entries[0].options[CONF_SHOW_GENERATION] is True


async def test_reauth_invalid_password_stays_in_form(hass: HomeAssistant, auth: AuthFactory) -> None:
    auth.discover_error = TauronAuthError()
    entry = MockConfigEntry(domain=DOMAIN, unique_id=METER_ID, data=dict(ENTRY_DATA), options=dict(DEFAULT_OPTIONS))
    entry.add_to_hass(hass)
    entry.async_start_reauth(hass)
    flow = hass.config_entries.flow.async_progress_by_handler(DOMAIN)[0]
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"username": USERNAME, "password": "bad"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "invalid_auth"}
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_options_flow_updates_options_and_validates_date(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=METER_ID,
        data=dict(ENTRY_DATA),
        options={**DEFAULT_OPTIONS, "show_configurable_sensors": True},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    payload = {
        "show_generation_sensors": True,
        "show_12_months_sensors": True,
        "show_balanced_sensors": False,
        "show_balanced_year_sensors": False,
        "show_configurable_sensors": True,
        "store_statistics": False,
    }
    result = await hass.config_entries.options.async_configure(result["flow_id"], payload)
    assert result["errors"] == {"show_configurable_sensors_date": "missing_configurable_start_date"}
    payload["show_configurable_sensors_date"] = "2026-02-03"
    result = await hass.config_entries.options.async_configure(result["flow_id"], payload)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["show_generation_sensors"] is True
    assert entry.options["show_12_months_sensors"] is True
    assert entry.options["show_configurable_sensors_date"] == "2026-02-03"


async def test_import_original_copies_settings_and_disables_original(hass: HomeAssistant) -> None:
    original_data = {
        "username": USERNAME,
        "password": PASSWORD,
        CONF_METER_ID: METER_ID,
        CONF_METER_NAME: METER_NAME,
        CONF_TARIFF: TARIFF,
    }
    original_options = {**DEFAULT_OPTIONS, "show_generation_sensors": True, "store_statistics": True}
    original = MockConfigEntry(
        domain=ORIGINAL_DOMAIN,
        data=original_data,
        options=original_options,
        title="eLicznik Home",
        source=config_entries.SOURCE_USER,
    )
    original.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    assert "import_original" in result["menu_options"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "import_original"})
    assert result["step_id"] == "import_original"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"original_entry": original.entry_id}
    )
    assert result["step_id"] == "import_original_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    new_entry = result["result"]
    assert new_entry.unique_id == METER_ID
    assert dict(new_entry.data) == original_data
    assert dict(new_entry.options) == original_options
    assert new_entry.title == "eLicznik Home"
    assert original.disabled_by is not None
    assert dict(original.data) == original_data
    assert dict(original.options) == original_options


async def test_import_yaml_copies_credentials_and_infers_options(hass: HomeAssistant) -> None:
    block = YamlBlock(
        key="sensor",
        config={
            "platform": "tauron_amiplus",
            CONF_METER_ID: METER_ID,
            "username": USERNAME,
            "password": PASSWORD,
            CONF_METER_NAME: None,
            "name": "Tauron",
            "monitored_variables": ["consumption_daily", "generation_daily", "balanced_daily"],
        },
        file="configuration.yaml",
        line="12",
    )
    hass.data[DATA_YAML_BLOCKS] = [block]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert "import_yaml" in result["menu_options"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "import_yaml"})
    assert result["step_id"] == "import_yaml"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_METER_ID: METER_ID})
    assert result["step_id"] == "import_yaml_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.unique_id == METER_ID
    assert entry.data["username"] == USERNAME
    assert entry.data["password"] == PASSWORD
    assert entry.options[CONF_SHOW_GENERATION] is True
    assert entry.options["show_balanced_sensors"] is True
    assert entry.options[CONF_STORE_STATISTICS] is True
