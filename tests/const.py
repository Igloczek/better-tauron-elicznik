"""Synthetic test constants (never real credentials, cookies or meter data)."""
from __future__ import annotations

USERNAME = "user@example.test"
PASSWORD = "test-password-not-real"
METER_ID = "1111_2222"
METER_NAME = "Home"
TARIFF = "G12W"
COOKIE_VALUE = "fake-session-cookie-value-9f8e7d"
COOKIE_NAME = "PHPSESSID"
COOKIE_SENTINEL = COOKIE_VALUE
ENTRY_DATA = {
    "username": USERNAME,
    "password": PASSWORD,
    "energy_meter_id": METER_ID,
    "energy_meter_name": METER_NAME,
    "tariff": TARIFF,
}
DEFAULT_OPTIONS = {
    "show_generation_sensors": False,
    "show_balanced_sensors": False,
    "show_balanced_year_sensors": False,
    "show_12_months_sensors": False,
    "show_configurable_sensors": False,
    "show_configurable_sensors_date": None,
    "store_statistics": False,
}
