"""Typed eLicznik errors carrying safe, public-safe reason codes only."""
from __future__ import annotations


class TauronError(Exception):
    """Base error. Messages carry no credentials, cookies, bodies or meter identifiers."""

    reason: str = "api_error"

    def __init__(
        self,
        reason: str | None = None,
        *,
        status: int | None = None,
        signature: str | None = None,
    ) -> None:
        self.reason = reason or self.reason
        self.status = status
        self.signature = signature
        super().__init__(self.reason)


class TauronAuthError(TauronError):
    """Credentials were rejected; the user must re-authenticate."""

    reason = "invalid_auth"


class TauronSessionExpired(TauronError):
    """The stored service session is no longer accepted (login page returned)."""

    reason = "session_expired"


class TauronRateLimitError(TauronError):
    """TAURON refused a login attempt or a protective login backoff is active."""

    reason = "rate_limited"


class TauronApiUnavailable(TauronError):
    """eLicznik is in maintenance/HTTP 5xx or answered HTML instead of data."""

    reason = "maintenance"
    maintenance: bool = True


class TauronConsentError(TauronApiUnavailable):
    """An HTML terms/consent page was returned instead of JSON/API data."""

    reason = "consent_page"
    maintenance = False


class TauronApiError(TauronError):
    """Unexpected HTTP status, JSON failure or API success:false answer."""

    reason = "api_error"


class TauronSchemaError(TauronError):
    """JSON shape changed or does not match what this version can read."""

    reason = "api_schema_mismatch"


class TauronConnectionError(TauronError):
    """Timeout or transport failure talking to TAURON."""

    reason = "cannot_connect"
