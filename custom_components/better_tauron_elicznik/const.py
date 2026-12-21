"""Constants for Better Tauron eLicznik."""
from __future__ import annotations

from datetime import timedelta
from typing import Final

from homeassistant.components.sensor import SensorStateClass
from homeassistant.const import Platform, UnitOfEnergy

DOMAIN: Final = "better_tauron_elicznik"
ORIGINAL_DOMAIN: Final = "tauron_amiplus"
STATISTICS_DOMAIN: Final = "tauron_importer"
DEFAULT_NAME: Final = "Better Tauron eLicznik"
# Existing Energy dashboard statistics keep their upstream metadata name.
STATISTIC_NAME_PREFIX: Final = "Tauron AMIplus"
PLATFORMS: Final[list[Platform]] = [Platform.SENSOR]

CONF_METER_ID: Final = "energy_meter_id"
CONF_METER_NAME: Final = "energy_meter_name"
CONF_TARIFF: Final = "tariff"
CONF_SHOW_GENERATION: Final = "show_generation_sensors"
CONF_SHOW_BALANCED: Final = "show_balanced_sensors"
CONF_SHOW_BALANCED_YEAR: Final = "show_balanced_year_sensors"
CONF_SHOW_12_MONTHS: Final = "show_12_months_sensors"
CONF_SHOW_CONFIGURABLE: Final = "show_configurable_sensors"
CONF_SHOW_CONFIGURABLE_DATE: Final = "show_configurable_sensors_date"
CONF_STORE_STATISTICS: Final = "store_statistics"

DEFAULT_OPTIONS: Final[dict[str, bool | str | None]] = {
    CONF_SHOW_GENERATION: False,
    CONF_SHOW_BALANCED: False,
    CONF_SHOW_BALANCED_YEAR: False,
    CONF_SHOW_12_MONTHS: False,
    CONF_SHOW_CONFIGURABLE: False,
    CONF_SHOW_CONFIGURABLE_DATE: None,
    CONF_STORE_STATISTICS: True,
}

CONST_DATE_FORMAT: Final = "%d.%m.%Y"
API_DATE_FORMAT: Final = "%Y-%m-%d"
CONST_MAX_LOOKUP_RANGE: Final = 7
CONST_URL_LOGIN: Final = "https://logowanie.tauron-dystrybucja.pl/login"
CONST_URL_SERVICE: Final = "https://elicznik.tauron-dystrybucja.pl"
CONST_URL_LOGIN_MOJ_TAURON: Final = "https://logowanie.tauron.pl/login"
CONST_URL_SERVICE_MOJ_TAURON: Final = "https://moj.tauron.pl"
CONST_URL_SELECT_METER: Final = f"{CONST_URL_SERVICE}/ustaw_punkt"
CONST_URL_ENERGY: Final = f"{CONST_URL_SERVICE}/energia/api"
CONST_URL_READINGS: Final = f"{CONST_URL_SERVICE}/odczyty/api"
CONST_URL_ENERGY_BUSINESS: Final = f"{CONST_URL_SERVICE}/energia/wo/api"
CONST_REQUEST_HEADERS: Final = {"cache-control": "no-cache"}
# Keep only cookies belonging to TAURON domains when persisting the session.
COOKIE_DOMAIN_SUFFIX: Final = "tauron-dystrybucja.pl"
# Only these session cookie names are ever persisted (case-insensitive); OIDC cookies are excluded.
SESSION_COOKIE_NAMES: Final = frozenset({"phpsessid", "asp.net_sessionid"})

# Security and untrusted-input bounds. TAURON HTML/JSON is untrusted data: requests stay on
# these exact HTTPS hosts, bodies are size-capped, parsers are linear and inputs are bounded.
TRUSTED_HTTPS_HOSTS: Final = frozenset(
    {
        "logowanie.tauron-dystrybucja.pl",
        "elicznik.tauron-dystrybucja.pl",
        "logowanie.tauron.pl",
        "moj.tauron.pl",
    }
)
MAX_RESPONSE_BYTES: Final = 2 * 1024 * 1024
MAX_REDIRECTS: Final = 5
MAX_METER_ID_LENGTH: Final = 64
MAX_METERS: Final = 100
MAX_CHART_ENTRIES: Final = 10_000
MAX_READINGS: Final = 5_000
MAX_USERNAME_LENGTH: Final = 256
MAX_PASSWORD_LENGTH: Final = 1024
MAX_METER_NAME_LENGTH: Final = 100
MAX_TARIFF_LENGTH: Final = 64
MAX_CONFIGURABLE_LOOKBACK_DAYS: Final = 366 * 5
MAX_RANGE_DAYS: Final = MAX_CONFIGURABLE_LOOKBACK_DAYS
MAX_CACHE_DAYS: Final = 5000
MAX_DATASET_ENTRIES: Final = 10_000
MAX_ZONE_NAMES: Final = 100

CONST_CONSUMPTION: Final = "consumption"
CONST_GENERATION: Final = "generation"
CONST_BALANCED: Final = "balanced"
CONST_READING: Final = "reading"
CONST_DAILY: Final = "daily"
CONST_MONTHLY: Final = "monthly"
CONST_YEARLY: Final = "yearly"
CONST_LAST_12_MONTHS: Final = "last_12_months"
CONST_CONFIGURABLE: Final = "configurable"

TYPE_CONSUMPTION_READING: Final = f"{CONST_CONSUMPTION}_{CONST_READING}"
TYPE_CONSUMPTION_DAILY: Final = f"{CONST_CONSUMPTION}_{CONST_DAILY}"
TYPE_CONSUMPTION_MONTHLY: Final = f"{CONST_CONSUMPTION}_{CONST_MONTHLY}"
TYPE_CONSUMPTION_YEARLY: Final = f"{CONST_CONSUMPTION}_{CONST_YEARLY}"
TYPE_CONSUMPTION_LAST_12_MONTHS: Final = f"{CONST_CONSUMPTION}_{CONST_LAST_12_MONTHS}"
TYPE_CONSUMPTION_CONFIGURABLE: Final = f"{CONST_CONSUMPTION}_{CONST_CONFIGURABLE}"
TYPE_GENERATION_READING: Final = f"{CONST_GENERATION}_{CONST_READING}"
TYPE_GENERATION_DAILY: Final = f"{CONST_GENERATION}_{CONST_DAILY}"
TYPE_GENERATION_MONTHLY: Final = f"{CONST_GENERATION}_{CONST_MONTHLY}"
TYPE_GENERATION_YEARLY: Final = f"{CONST_GENERATION}_{CONST_YEARLY}"
TYPE_GENERATION_LAST_12_MONTHS: Final = f"{CONST_GENERATION}_{CONST_LAST_12_MONTHS}"
TYPE_GENERATION_CONFIGURABLE: Final = f"{CONST_GENERATION}_{CONST_CONFIGURABLE}"
TYPE_BALANCED_DAILY: Final = f"{CONST_BALANCED}_{CONST_DAILY}"
TYPE_BALANCED_MONTHLY: Final = f"{CONST_BALANCED}_{CONST_MONTHLY}"
TYPE_BALANCED_YEARLY: Final = f"{CONST_BALANCED}_{CONST_YEARLY}"
TYPE_BALANCED_LAST_12_MONTHS: Final = f"{CONST_BALANCED}_{CONST_LAST_12_MONTHS}"
TYPE_BALANCED_CONFIGURABLE: Final = f"{CONST_BALANCED}_{CONST_CONFIGURABLE}"

# Upstream kept the older generation reading metadata (TOTAL) while consumption reading is
# TOTAL_INCREASING. That is part of the drop-in compatibility surface (FORK.md).
SENSOR_TYPES: Final[dict[str, dict[str, str | SensorStateClass]]] = {
    TYPE_CONSUMPTION_READING: {
        "name": "Current consumption reading",
        "state_class": SensorStateClass.TOTAL_INCREASING,
    },
    TYPE_CONSUMPTION_DAILY: {"name": "Daily energy consumption", "state_class": SensorStateClass.TOTAL},
    TYPE_CONSUMPTION_MONTHLY: {"name": "Monthly energy consumption", "state_class": SensorStateClass.TOTAL},
    TYPE_CONSUMPTION_YEARLY: {"name": "Yearly energy consumption", "state_class": SensorStateClass.TOTAL},
    TYPE_CONSUMPTION_LAST_12_MONTHS: {
        "name": "Last 12 months energy consumption",
        "state_class": SensorStateClass.TOTAL,
    },
    TYPE_CONSUMPTION_CONFIGURABLE: {
        "name": "Configurable energy consumption",
        "state_class": SensorStateClass.TOTAL,
    },
    TYPE_GENERATION_READING: {"name": "Current generation reading", "state_class": SensorStateClass.TOTAL},
    TYPE_GENERATION_DAILY: {"name": "Daily energy generation", "state_class": SensorStateClass.TOTAL},
    TYPE_GENERATION_MONTHLY: {"name": "Monthly energy generation", "state_class": SensorStateClass.TOTAL},
    TYPE_GENERATION_YEARLY: {"name": "Yearly energy generation", "state_class": SensorStateClass.TOTAL},
    TYPE_GENERATION_LAST_12_MONTHS: {
        "name": "Last 12 months energy generation",
        "state_class": SensorStateClass.TOTAL,
    },
    TYPE_GENERATION_CONFIGURABLE: {"name": "Configurable energy generation", "state_class": SensorStateClass.TOTAL},
    TYPE_BALANCED_DAILY: {"name": "Daily balance", "state_class": SensorStateClass.TOTAL},
    TYPE_BALANCED_MONTHLY: {"name": "Monthly balance", "state_class": SensorStateClass.TOTAL},
    TYPE_BALANCED_YEARLY: {"name": "Yearly balance", "state_class": SensorStateClass.TOTAL},
    TYPE_BALANCED_LAST_12_MONTHS: {"name": "Last 12 months balance", "state_class": SensorStateClass.TOTAL},
    TYPE_BALANCED_CONFIGURABLE: {"name": "Configurable balance", "state_class": SensorStateClass.TOTAL},
}

SENSOR_UNIT: Final = UnitOfEnergy.KILO_WATT_HOUR

DEFAULT_UPDATE_INTERVAL: Final = timedelta(hours=8, minutes=30)

# Health / repair thresholds.
FAILURE_THRESHOLD: Final = 2
LOGIN_THROTTLE_WINDOW: Final = timedelta(minutes=10)
LOGIN_THROTTLE_LIMIT: Final = 3
LOGIN_PROTECTIVE_BACKOFF: Final = timedelta(minutes=30)
RATE_LIMIT_BACKOFF: Final = timedelta(minutes=30)
RATE_LIMIT_BACKOFF_CAP: Final = timedelta(hours=4)

# Diagnostics: never include credential or meter identifying values.
REDACTED: Final = "<redacted>"
DATA_YAML_BLOCKS: Final = f"{DOMAIN}_yaml_blocks"
SAFE_DIAGNOSTIC_OPTION_KEYS: Final = frozenset(
    {
        CONF_SHOW_GENERATION,
        CONF_SHOW_BALANCED,
        CONF_SHOW_BALANCED_YEAR,
        CONF_SHOW_12_MONTHS,
        CONF_SHOW_CONFIGURABLE,
        CONF_STORE_STATISTICS,
    }
)
