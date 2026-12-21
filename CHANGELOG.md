# Changelog

## 0.1.0 - 2026-12-21

### Added

- **A modern drop-in replacement for Tauron AMIplus.** Better Tauron eLicznik has its own
  domain, `better_tauron_elicznik`, and installs side by side with the original
  `tauron_amiplus` integration in Home Assistant 2026.9 or newer.
- **Import from Tauron AMIplus.** The setup menu (and **Discovered** once the original has
  entries) offers to import an existing entry. Data, options and the stored eLicznik session are
  copied, the device and entities move over with their entity IDs, unique IDs and dashboards,
  and the original entry is only disabled — never deleted or edited — after you confirm. Deleting
  the imported entry gives the device and entities back to the original if it is still installed.
- **Existing YAML setups keep working.** A legacy `sensor:` block with
  `platform: tauron_amiplus` is imported with its credentials and options; a Repairs issue then
  shows the block to remove and restart. Legacy entity unique IDs are moved to the new entry so
  entity IDs and history stay.
- **Survives eLicznik maintenance and HTTP 503 pages.** Maintenance/HTML responses no longer
  wipe your dashboard: the integration keeps the last good values (with `stale: true` and
  timestamps), types the outage as an update failure instead of a login failure, keeps the
  session for when the service returns, and explains the state under **Settings → Repairs** and
  in **Download diagnostics**. Thanks to @marcelkantor for reporting the HTML responses in
  upstream [#310](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/310).
- **Clear Repairs and redacted diagnostics.** Repairs issues cover eLicznik/API outages, repeated
  rate limiting, statistics failures, leftover YAML blocks, the disabled original entry and a
  competing statistics writer. One-click **Download diagnostics** reports versions, options,
  cache and health counters and endpoint signatures without credentials, cookies, tokens, meter
  IDs or response bodies.
- **Services in the new domain.** `better_tauron_elicznik.download_statistics` refills hourly
  statistics from a date; `better_tauron_elicznik.clear_cache` clears the local daily cache.
  Both validate that the selected device belongs to this integration.
- **Persistent daily cache and non-blocking startup.** Downloaded days are cached in Home
  Assistant storage, so restarts no longer re-fetch the whole year; the first refresh runs in
  the background and the cache cut-off follows the configured sensor options.
- **Bun + TypeScript project scripts and dual Home Assistant checks.** `scripts/verify`,
  `scripts/guard` and `scripts/delete_shipped_prereleases.ts` have no third-party runtime
  dependencies and are covered by `bun test tests/scripts`; CI tests the newest supported Home
  Assistant and the minimum 2026.9.0, plus hassfest and HACS, with no scheduled workflows.

### Security

- **Credential-safe login and redirects.** Login form actions extracted from TAURON HTML are
  resolved and validated against exact HTTPS TAURON hosts; every redirect is validated the same
  way, downgrades and lookalike hosts are refused, and password-carrying POST bodies are never
  resent across origins or after method-changing redirects.
- **Bounded, linear parsing and requests.** Response bodies are size-capped and requests time out;
  HTML uses a linear HTML parser with bounded meter lists, chart entries and readings; JSON
  errors and unexpected shapes become typed errors; non-finite numbers are ignored; cache and
  store reads reject corrupt or oversized data.
- **Redacted by default.** Credentials, session cookies (including Keycloak/OIDC names), OIDC
  tokens, email/logins, meter IDs and meter names never appear in logs (including `DEBUG`),
  exception messages/tracebacks, diagnostics, entity attributes or cache files; cache binding
  uses a non-reversible meter tag. `SECURITY.md` documents private reporting and testing scope.
- **Input bounds.** Config/options/reauth forms bound names, lengths and dates (5-year history
  window); `download_statistics` rejects future or too-old dates and invalid devices; metric
  ranges enforce a 5-year cap. Service/config inputs cannot drive unbounded loops.
- **Supply-chain hardening.** GitHub Actions are pinned to full commit SHAs with minimal
  permissions and `persist-credentials: false`; Docker check images are digest-pinned; release
  tags are validated through an environment variable rather than interpolated into shell code.
  Ruff bandit (`S`) rules run in `scripts/verify`, backed by dedicated `tests/test_security.py`
  regression tests. Dependency audit: no runtime requirements beyond Home Assistant built-ins.

### Changed

- The integration is named **Better Tauron eLicznik** with domain `better_tauron_elicznik` and
  release asset `better_tauron_elicznik.zip`; config entry keys and option keys keep the
  upstream names and defaults.
- **Re-authentication** updates the existing config entry instead of trying to create a new one;
  credentials and options are preserved (`ConfigEntryAuthFailed` and the options flow).
- **Session handling** restores and validates the stored eLicznik session before logging in
  again. A persistent protective throttle (3 login POSTs in 10 minutes, then a 30-minute pause)
  and exponential back-off for rate limiting replace repeated logins after every restart.
- **Statistics metadata and IDs stay compatible** with Tauron AMIplus: data is still written to
  `tauron_importer` statistic IDs with the same suffixes and zone names, and generation reading
  keeps its upstream `state_class: total` (consumption reading stays `total_increasing`).
- **Upstream is read-only.** Fork releases use only this repository's own `vX.Y.Z` tags from
  v0.1.0; nothing is posted or pushed upstream.
- The unused `requests` runtime requirement was removed; Home Assistant already provides
  `aiohttp`. The minimum Home Assistant version is 2026.9.0, on Python 3.14.

### Fixed

- **HTML maintenance pages/HTTP 503 no longer leave every sensor unknown without explanation**
  (upstream [#310](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/310),
  thanks @marcelkantor); last-known-good values and cookies are kept and diagnostics name the
  endpoint status and signature.
- **Entity creation crashes from the deprecated `via_device` parameter on Home Assistant
  2026.9/2026.12** (upstream
  [#286](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/286)
  thanks @frontier74, [#291](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/291)
  and [#290](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/290)
  thanks @ArmenVanlasso, [#298](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/298)
  thanks @lkostrowski, [#308](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/308)
  thanks @eximius313; upstream PRs
  [#289](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/289)
  thanks @skoczo and
  [#293](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/293)
  thanks @morbiasz).
- **Missing or unknown tariff zones crashing balanced sensors and history** (upstream
  [#261](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/261)
  thanks @andrzejkla, [#273](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/273)
  thanks @adalbert681; upstream PR
  [#293](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/293)
  and closed PRs
  [#265](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/265)
  thanks @bzyx,
  [#256](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/256)
  thanks @szkocot).
- **Null/missing `EC` values crashing statistics and balanced data** (closed upstream PRs
  [#250](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/250)
  thanks @tusek,
  [#257](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/257)
  thanks @grest).
- **`KeyError: 0` when consumption and generation cover a different number of hours** (upstream
  [#299](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/299)
  thanks @krzysztof-siudzinski). Balanced series now pair hours by `(Date, Hour)`, exclude
  unpaired hours and skip empty datasets without stopping other statistics.
- **Lost hour in hourly statistics on the autumn DST change** (upstream PR
  [#304](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/304)
  thanks @afnbabfA): the repeated local hour is written as its second occurrence (`fold=1`).
- **Data updates failing on 29 February** (upstream PR
  [#305](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/305)
  thanks @afnbabfA). The helper falls back to 28 February in the previous year.
- **Session cookie values and response bodies in debug logs** (upstream PR
  [#305](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/305)
  thanks @afnbabfA). Logs name what failed, never cookie values, credentials or HTML/JSON bodies.
- **Daily sensors showing 0 or a partial previous day** (upstream PR
  [#306](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/306)
  thanks @afnbabfA). Daily sensors use the last complete day (with the same day for consumption
  and generation when balanced sensors need it) and fall back to yesterday if none is complete.
- **Blocking Home Assistant startup and re-downloading cached days after every restart**
  (upstream
  [#283](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/283)
  thanks @tj57, [#307](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/307)
  thanks @pupvesper; upstream PR
  [#301](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/301)
  thanks @przymul). The first refresh runs in the background and cached days persist; the cache
  cut-off now matches the configured range.
- **Login lockout after repeated restarts** (upstream
  [#278](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/278)
  thanks @3jam3). The stored session is validated first, and login attempts are throttled across
  restarts and rate limits backed off exponentially.
- **Re-authentication after a password change failed with "Creates a new entry in a 'reauth'
  flow"** (upstream
  [#296](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/296)
  thanks @Straq). Reauth updates the existing entry and keeps its options.
- **A tariff change kept showing the old tariff** (upstream
  [#300](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/300)
  thanks @lakusz1github). The tariff is compared on every successful update and the device and
  sensor attributes are updated.
- **Duplicate entries and unique ID errors at setup** (upstream
  [#183](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/183)
  thanks @3jam3,
  [#280](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/280)
  thanks @travnick). Config flow, discovery and import deduplicate by meter ID and setup errors
  are isolated so one failure cannot take down Home Assistant startup.
- **Missing current consumption reading entity** (upstream
  [#302](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/302)
  thanks @darth-aragoth). All upstream sensor types are created reliably and keep their last
  known value during outages instead of disappearing.
- **Statistics updates no longer discard fresh sensor data or stop other statistics.** Each
  statistic is written in isolation; a failure surfaces as a Repairs issue and in diagnostics.
- **Manual statistics download actually refills the requested range.** `download_statistics`
  anchors the cumulative sum at the row before `start_date` and rewrites the hourly entries from
  there, so gaps, corrections and deleted history can be restored.
- **Legacy YAML adoption covers real YAML-platform rows.** Registry rows with no config entry
  (`tauron-yaml-<meter>-<type>`) are adopted with entity IDs preserved once the old YAML block
  and its loaded entities are gone; malformed `Hour`/`Date` values are rejected as incomplete
  instead of breaking statistics, and restored extra attributes/values are validated
  (finite numbers, allowlisted attributes).
- **Statistics single-writer guard.** The fork refuses to write `tauron_importer` statistics
  while an enabled original entry, an active legacy YAML block or a second fork entry covers the
  same meter, and explains the conflict in **Settings → Repairs** instead of writing duplicates.
