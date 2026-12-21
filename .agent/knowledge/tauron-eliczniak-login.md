# eLicznik login/session knowledge

- Login is the TAURON Keycloak form flow (moved from CAS to Keycloak upstream in PR #270); it
  needs its own `async_create_clientsession` cookie jar and persists only TAURON-domain
  `PHPSESSID` / `ASP.NET_SessionId` session cookies (never Keycloak OIDC cookies).
- Restore and validate the stored session before any login. A GET validation that receives
  maintenance/503 HTML is treated as unavailable and keeps cookies; only an invalid/rejected
  session clears the store.
- A persisted protective throttle pauses login for 30 minutes after 3 login POSTs within 10
  minutes; HTTP 429/rate-limit responses back off 30 minutes doubling to 4 hours and reset on
  success. Config/reauth interactive flows are exempt. No fixed startup delay or jitter is used.
- Never log credentials, cookie values (`PHPSESSID`, `ASP.NET_SessionId`), CSRF/request
  verification tokens, response bodies or meter IDs; upstream PR #305 added cookie-name-only
  logging, and this fork never logs cookie values or bodies at all.
- Diagnostics and test fixtures must not include session stores or real meter data; tests use
  synthetic sentinels and assert they never appear in logs or diagnostics.
