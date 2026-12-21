"""Secrets must never appear in logs, error messages or diagnostics."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import pytest

from custom_components.better_tauron_elicznik.client import TauronClient
from custom_components.better_tauron_elicznik.const import (
    CONST_URL_ENERGY,
    CONST_URL_READINGS,
    CONST_URL_SELECT_METER,
    DEFAULT_OPTIONS,
    DOMAIN,
)
from custom_components.better_tauron_elicznik.exceptions import TauronApiUnavailable, TauronAuthError
from tests.const import (
    COOKIE_NAME,
    COOKIE_VALUE,
    ENTRY_DATA,
    METER_ID,
    METER_NAME,
    PASSWORD,
    USERNAME,
)
from tests.fakes import FakeResponse, FakeSession, set_cookie
from tests.helpers import LOGIN_ERROR_HTML, LOGIN_HTML, LOGIN_MAINTENANCE_HTML, CONSENT_HTML, meter_page, select_page

pytestmark = pytest.mark.usefixtures("recorder_mock")

SECRETS = [PASSWORD, USERNAME, METER_ID, COOKIE_VALUE]


async def test_secrets_never_logged_during_login_fetch_and_failures(
    hass, hass_storage, caplog: pytest.LogCaptureFixture
) -> None:
    session = FakeSession()
    session.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
    session.route(
        "POST",
        lambda url: url.path == "/realms/ext/login-act",
        lambda m, u, d, s: (
            set_cookie(s, COOKIE_NAME, COOKIE_VALUE, str(u)),
            FakeResponse(text=meter_page()),
        )[1],
    )
    session.route(
        "POST",
        lambda url: str(url).startswith(CONST_URL_SELECT_METER),
        FakeResponse(text=select_page()),
    )

    def energy(method, url, data, sess):
        return FakeResponse(status=503, text=LOGIN_MAINTENANCE_HTML)

    session.route("POST", lambda url: str(url).startswith(CONST_URL_ENERGY), energy)
    session.route(
        "POST",
        lambda url: str(url).startswith(CONST_URL_READINGS),
        FakeResponse(status=200, text=CONSENT_HTML),
    )
    client = TauronClient(
        hass,
        "entry-logs",
        USERNAME,
        PASSWORD,
        METER_ID,
        dict(DEFAULT_OPTIONS),
        session=session,
        now=lambda: datetime(2026, 12, 21, 12, tzinfo=timezone.utc),
    )
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(TauronApiUnavailable) as first:
            await client.async_fetch()
        assert all(secret not in str(first.value) for secret in SECRETS)

        session.routes.clear()
        session.route("GET", lambda url: url.path == "/login", FakeResponse(text=LOGIN_HTML))
        session.route("POST", lambda url: url.path == "/realms/ext/login-act", FakeResponse(text=LOGIN_ERROR_HTML))
        client2 = TauronClient(
            hass,
            "entry-logs-2",
            USERNAME,
            PASSWORD,
            METER_ID,
            dict(DEFAULT_OPTIONS),
            session=session,
            now=lambda: datetime(2026, 12, 21, 12, tzinfo=timezone.utc),
        )
        with pytest.raises(TauronAuthError) as second:
            await client2.async_fetch()
        assert all(secret not in str(second.value) for secret in SECRETS)
    ours = "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.better_tauron_elicznik")
    )
    for secret in [*SECRETS, METER_NAME]:
        assert secret not in ours
    ours = "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.better_tauron_elicznik")
    )
    assert METER_NAME not in ours
    assert "maintenance" in str(first.value)


async def test_coordinator_logs_do_not_contain_secrets(hass, monkeypatch, caplog: pytest.LogCaptureFixture) -> None:
    from tests.harness import MockConfigEntry

    class RawDataFactory:
        pass

    async def failing_fetch(self):
        raise TauronApiUnavailable("maintenance", status=503)

    monkeypatch.setattr(TauronClient, "async_fetch", failing_fetch)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=METER_ID,
        data=dict(ENTRY_DATA),
        options=dict(DEFAULT_OPTIONS),
        title="eLicznik Home",
    )
    entry.add_to_hass(hass)
    with caplog.at_level(logging.DEBUG):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    ours = "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.better_tauron_elicznik")
    )
    for secret in [*SECRETS, METER_NAME]:
        assert secret not in ours
