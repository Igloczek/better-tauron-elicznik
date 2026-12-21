"""Synthetic eLicznik payload builders and HTML pages (no real data)."""
from __future__ import annotations

from typing import Any, ClassVar

from .const import METER_ID, METER_NAME, TARIFF, USERNAME

LOGIN_ACTION = "https://logowanie.tauron-dystrybucja.pl/realms/ext/login-act?execution=abc&amp;tab=1"
LOGIN_HTML = (
    '<!DOCTYPE html><html><body><form id="kc-form-login" class="login-form" '
    f'action="{LOGIN_ACTION}" method="post">'
    '<input name="username" type="email"><input name="password" type="password">'
    '<input name="credentialId" type="hidden" value=""></form></body></html>'
)
LOGIN_ERROR_HTML = (
    '<!DOCTYPE html><html><body><div class="alert">Invalid username or password.</div>'
    '<form id="kc-form-login" action="https://logowanie.tauron-dystrybucja.pl/realms/ext/login-act" method="post">'
    '<input name="username" type="email"><input name="password" type="password"></form></body></html>'
)
RATE_LIMIT_HTML = (
    '<html><body><p>Przekroczono maksymalną liczbę logowań.</p>'
    '<form id="kc-form-login" action="https://logowanie.tauron-dystrybucja.pl/realms/ext/login-act"></form>'
    "</body></html>"
)
LOGIN_MAINTENANCE_HTML = "<!DOCTYPE html><html><body><h1>Przerwa techniczna</h1></body></html>"
CONSENT_HTML = (
    "<!DOCTYPE html><html><body><h1>Regulamin i zgoda</h1>"
    "<form><input name='accept' value='1'></form></body></html>"
)
UNEXPECTED_HTML = "<!DOCTYPE html><html><body><p>Something else entirely</p></body></html>"


def meter_page(*, username: str = USERNAME, extra_meters: bool = True) -> str:
    options = (
        f'<option value="{METER_ID}" data-data=\'{{"type": "G"}}\'>{METER_NAME} meter</option>'
    )
    if extra_meters:
        options += '<option value="3333_4444" data-data=\'{"type": "WO"}\'>Business &amp; Co</option>'
    return (
        f"<!DOCTYPE html><html><body><span>{username}</span>"
        f'<select name="site[client]">{options}</select></body></html>'
    )


def select_page(*, tariff: str = TARIFF) -> str:
    return (
        "<!DOCTYPE html><html><body><script>const METER = {"
        f"Tariff: '{tariff}', MainProfilName: 'Pobór'}};</script></body></html>"
    )


def chart_payload(
    *,
    date: str = "2026-12-20",
    hours: int = 24,
    zone: str = "1",
    zone_names: dict[str, str] | None = None,
    ec_values: list[float | None] | None = None,
    statuses: list[str | None] | None = None,
    use_values: bool = False,
    chart_zones: dict[str, list[bool]] | None = None,
) -> dict[str, Any]:
    values = ec_values if ec_values is not None else [float(index + 1) for index in range(hours)]
    names = zone_names if zone_names is not None else {"1": "Cała doba"}
    all_data: Any
    if use_values:
        all_data = None
    else:
        all_data = [
            {
                "EC": values[index],
                "Date": date,
                "Hour": index + 1,
                "Zone": zone,
                "Status": "0" if statuses is None else statuses[index],
            }
            for index in range(hours)
        ]
    data: dict[str, Any] = {
        "allData": all_data,
        "values": values,
        "chartZones": chart_zones or {zone: [True] * hours},
        "zonesName": names,
        "tariff": TARIFF,
        "sum": sum(value for value in values if value is not None),
    }
    return {"success": True, "data": data}


def reading_payload(
    *,
    value: Any = 1234.5,
    date: str = "2026-12-20",
    s1: Any = 500.0,
    s2: Any = 400.0,
    s3: Any = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {"C": value, "Date": date}
    if s1 is not None:
        entry["S1"] = s1
    if s2 is not None:
        entry["S2"] = s2
    if s3 is not None:
        entry["S3"] = s3
    return {"success": True, "data": [entry]}


class FakeAuth:
    """Config-flow auth double (no network)."""

    instances: ClassVar[list[FakeAuth]] = []

    def __init__(self, hass: Any, username: str, password: str) -> None:
        self.hass = hass
        self.username = username
        self.password = password
        self.closed = False
        self.meters: list[Any] = []
        self.error: Exception | None = None
        self.tariff = TARIFF
        self.selected: str | None = None
        FakeAuth.instances.append(self)

    async def async_discover_meters(self) -> list[Any]:
        if self.error is not None:
            raise self.error
        return list(self.meters)

    async def async_select_meter(self, meter_id: str) -> str:
        if self.error is not None:
            raise self.error
        self.selected = meter_id
        return self.tariff

    async def async_close(self) -> None:
        self.closed = True
