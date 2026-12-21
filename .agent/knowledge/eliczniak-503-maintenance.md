# eLicznik maintenance and HTTP 503

Observed on 2026-12-21: the eLicznik root (`https://elicznik.tauron-dystrybucja.pl/`) redirected
to `/redirect_pwl` and returned an HTTP 503 maintenance HTML page, while the login endpoint still
answered HTTP 200. Earlier maintenance windows similarly returned HTML pages (maintenance,
consent/terms, login) instead of the JSON data responses. Upstream v2.7.3 treated any response
not starting with `{"success":true` as empty data, leaving every sensor `unknown` without an
error (#310); screenshot-style HTML also broke regex parsing.

Fork handling:

- HTML pages, 502/503/504 and `/redirect_pwl` are typed maintenance/unavailable failures, never
  login failures: cookies and last known data are kept, sensors show last-known-good values as
  `stale`, and the coordinator retries in the background. A login is not forced.
- Consent/terms HTML and login-page HTML invalidate/relogin at most once, then raise typed
  failures; invalid JSON and `success:false`/schema mismatches are typed failures too.
- Diagnostics keep per-endpoint HTTP status, content type and a signature code (never the body,
  URL or cookies). Logs never include body text, cookie values, credentials or meter IDs.
- Repairs shows `api_unavailable` immediately for maintenance/HTML signatures (non-fixable), and
  after two generic consecutive failures; it clears on recovery or when the entry is removed.
- Public stable releases are held while eLicznik returns 503: a live end-to-end check must pass
  after recovery before tagging/releasing (see RELEASING.md).

Do not close an issue as a code bug while eLicznik is in maintenance; point reporters to the FAQ
entry `#eliczniak-maintenance`.
