# Architecture

Where things live in `custom_components/better_tauron_elicznik/` and how data moves. The
compatibility surface is documented in [FORK.md](../FORK.md); the release gate and checks are in
[RELEASING.md](../RELEASING.md) and [CONTRIBUTING.md](../CONTRIBUTING.md).

## Setup and configuration

- `__init__.py`: builds typed runtime data on the config entry, registers services once in
  `async_setup`, forwards the sensor platform with `update_before_add=False`, starts the first
  `coordinator.async_refresh()` as a background task (`entry.async_create_background_task`) and
  returns immediately. It installs the update listener and schedules a reload on option changes.
- `config_flow.py`: user menu offers **Import from Tauron AMIplus** when original entries exist
  and manual setup. Manual setup takes the eLicznik username/password, performs one
  login/discovery, lets the user select the meter (unique ID = meter ID, title
  `eLicznik <meter_name>`), and collects the shared options schema. A discovery flow
  (`SOURCE_INTEGRATION_DISCOVERY`) deduplicates by meter ID. Reauth validates credentials and
  updates the existing entry with `async_update_reload_and_abort`, preserving options. The entry
  `VERSION` starts at 1 with a migration stub for future schema changes.
- `options_flow.py`: edits the same option keys as config flow and reloads the entry on save;
  validation keeps `show_configurable_sensors_date` required when configurable sensors are on.
- `migration.py`: import from `tauron_amiplus` and legacy YAML adoption, including registry
  takeover and Repairs helpers. Import copies entry data, options and the stored eLicznik session
  after the user confirms; it creates this fork's entry and disables (`disabled_by=user`) the
  original entry. Entity and device takeover uses
  `entity_registry.async_update_entity_platform(..., new_config_entry_id=..., new_unique_id=...
  when YAML)` and `device_registry.async_update_device` with remapped identifiers; it only clears
  `disabled_by` when `disabled_by == CONFIG_ENTRY` and never takes over from a loadable original.
  Deleting the imported entry restores registry ownership to the disabled original and
  re-enables it when installed. Legacy YAML blocks (`platform: tauron_amiplus`) are detected with
  `config_per_platform(config, "sensor")` in `async_setup` and lazily from
  `configuration.yaml` when the config flow opens for a pure-YAML install, and imported with
  inferred options; a
  `yaml_block` Repair lists the redacted file/line block to remove and restart. Registry rows
  from an unloaded legacy YAML platform (platform `tauron_amiplus`, no config entry, unique IDs
  `tauron-yaml-<meter>-<type>`) are adopted into the new entry with IDs
  `tauron-<meter>-<type>` and entity IDs preserved; takeover waits until the old YAML platform
  loaded entities are gone (retrying at later setups while the Repair stays open), never
  overwrites an existing target unique ID (the new entry wins), and YAML-origin rollback is
  documented as one-way in FORK.md.

## eLicznik access and session

- `auth.py`: Keycloak form login using its own `async_create_clientsession` cookie jar, meter
  and tariff discovery, session restore/validation, cookie persistence and response
  classification. Every request URL, HTML-extracted form action and redirect is validated as
  HTTPS on the exact allowlisted TAURON hosts (`TRUSTED_HTTPS_HOSTS`); cross-origin or
  method-changing redirects never resend credential POST bodies, redirects are bounded, and
  response bodies are capped at 2 MiB before decoding. Restoring a stored session runs before any login: a GET validates it, HTML
  maintenance/503 during validation raises typed unavailable and keeps cookies; a rejected or
  invalid session clears the store. Response classification distinguishes JSON success,
  `success: false`/schema mismatch, maintenance (502/503/504, `/redirect_pwl` or maintenance
  HTML), consent/terms HTML, login-page HTML (invalidate, log in once, retry) and invalid JSON.
  Logs name only statuses, error types and signature codes: never bodies, cookies, credentials or
  meter IDs. Parsers use a linear `HTMLParser`, bounded collections and non-backtracking regexes;
  transport/parsing errors raise value-free typed reasons without chaining raw library errors.
- `store.py`: typed Home Assistant `Store` keys and wrappers (session, daily cache, persisted
  login throttle and pure throttle decisions). The protective throttle pauses after 3 login POSTs
  in 10 minutes for 30 minutes; rate limits use exponential backoff (30 minutes doubling to a
  4-hour cap), reset on success. Interactive config/reauth flows are exempt. There is no fixed
  startup delay or jitter.
- `client.py`, `cache.py`, `parsing.py`: `TauronClient.async_update` orchestrates session
  restore/validation, throttle, login, meter/tariff selection, readings and data endpoints,
  daily last-complete-day lookup (up to 7 days; joint consumption/generation when balanced
  options need it; yesterday fallback when none is complete), and range aggregation from the
  persistent daily cache. The cache is meter-bound in storage by a non-reversible meter tag
  (never the raw meter ID), save is delay-saved and final, corrupt/oversized data is tolerated,
  and the pruning cut-off follows the enabled options (default `today - 32 days`, extended for
  12-month, yearly and configurable ranges, bounded to 5 years). Partial endpoint failures return
  typed reasons instead of overwriting good data. No request body, HTML body, cookie value or
  meter ID is logged; service/config date ranges and input lengths are bounded.

## Coordinator, entities and state

- `coordinator.py`: `DataUpdateCoordinator[RawData]` with `config_entry=entry`. Authentication
  failures raise `ConfigEntryAuthFailed` (Home Assistant reauth, no duplicate repair issue);
  maintenance, consent, rate-limit, API and connection failures raise `UpdateFailed`. The last
  successful `RawData` stays retained. Health state records reason/status/signature codes,
  consecutive failures, cache counts, unpaired hours, last success and per-endpoint
  status/content-type/signature (never a body or URL). On a tariff change it updates the device
  registry `sw_version` once and keeps sensor `tariff` attributes current. Statistics run after
  data acceptance in an isolated try/except: a statistics error never discards fresh data and
  raises `statistics_failed`.
- `entity.py`, `sensor.py`: `RestoreEntity` + `CoordinatorEntity` + `SensorEntity` with restored
  native value and an allowlist of restored attributes (`tariff`, date range, sums and zone
  attributes). Availability: with a value and successful update → available fresh; with a value
  and failure/partial data → available `stale` with `stale: true`, `last_successful_update` and
  `stale_since`; before any value exists → unavailable. Outages never overwrite values with
  `unknown`. Device info carries no `via_device`; sensor types, names, units, attributes and
  state classes match upstream (including the preserved generation-reading
  `state_class: total`).
- `issues.py` (Repairs): translated non-fixable issues for `api_unavailable` (immediately on
  maintenance/HTML signature; after two consecutive generic failures), `rate_limited` (after
  repeated backoff), `statistics_failed`, `yaml_block` (redacted block/file/line),
  `original_left` (old entry disabled, safe to delete/uninstall) and `statistics_conflict` or
  `original_conflict` (single-writer pauses). Issues clear on recovery, removal or deletion;
  keys and translations exist in English and Polish and diagnostics lists only active keys.

## Statistics and services

- `statistics.py`: writes external long-term statistics to domain `tauron_importer`, preserving
  upstream statistic IDs/metadata: `tauron_importer:<meter_id>_<suffix>` and
  `_zone_<zone_id>` suffixes, unit kWh, `unit_class: energy` and the stable metadata name prefix
  `Tauron AMIplus`. Autumn DST maps a repeated local hour to `fold=1`; the 29 February helper
  falls back to 28 February of the previous year; null/missing `EC` values are filtered; empty
  datasets are skipped; balanced series include only hours present in both consumption and
  generation keyed by `(Date, Hour)`, excluding unpaired hours (counted in health). Each
  statistic is written in isolation. Statistics are not written while another enabled writer
  covers the same meter (single-writer guard). An explicit `start_date` backfill anchors the
  cumulative sum at the last row before the range and rewrites entries from that date onward.
- `services.py` + `services.yaml`: `better_tauron_elicznik.download_statistics` (`device_id`,
  `start_date`) refills statistics from the date and `better_tauron_elicznik.clear_cache`
  (`device_id`) clears memory and persistent cache. Device IDs are validated as devices of this
  integration; failures raise `ServiceValidationError`. No old-domain service aliases exist.

## Diagnostics, reports and privacy

- `diagnostics.py`: side-effect-free snapshot built from the entry/coordinator and health
  record (no network, never calls the client). Includes versions, tariff, non-secret options,
  health/reason codes/counts, cache summary, active repair keys, data availability and zone
  names, and endpoint status/content-type/signature. Never includes username, password, meter ID
  or name, cookies, session store, HTML/URLs or response bodies. Tests inject fake secrets into
  stores/data and assert they are absent; downloading diagnostics never triggers a refresh.
- `docs/report-a-problem.md` and `.agents/skills/report-problem/SKILL.md`: the manual,
  read-only agent reporting procedure (browser/API/WebSocket or the already-redacted diagnostics
  download), explicit redaction list and confirmation before posting. There is no dedicated
  report script/CLI in this repository; the skill must not claim one exists.

## Tests and project checks

- `tests/`: pytest with synthetic fixtures and a fake eLicznik (no live API, real credentials,
  cookies, meter IDs or consumption data). Coverage includes login/session/classification,
  HTML/503/consent/schema handling, cache persistence/corruption/cut-off, 29 February and DST,
  last complete day, balanced zones/unpaired/null values, statistics IDs/continuity, config,
  options, reauth, discovery, import/migration/takeover/rollback, YAML adoption and conflicts,
  RestoreEntity/stale availability, non-blocking setup, throttle persistence, services,
  diagnostics/log redaction, manifest/HACS/translations/scripts metadata, and
  `tests/test_security.py` (hostile form actions/redirects/HTTPS downgrades, credential-body
  suppression, redaction sentinels in logs/diagnostics/attributes/caches, oversized/deep/ReDoS
  inputs, malformed HTML/JSON and service/config bounds). Ruff's `S` (bandit) rules run in
  `scripts/verify`; `SECURITY.md` records private reporting and the no-third-party-probing rule. Tests run on the
  latest Home Assistant (`pytest-homeassistant==2026.12.2`) and minimum 2026.9.0
  (`pytest-homeassistant-custom-component==0.13.363`) on Python 3.14.
- `scripts/verify` (Bun + TypeScript, no third-party dependencies): `--full` runs
  `bun test tests/scripts`, oss checks (`oss_check`, `oss_faq --check`), ruff, mypy and pytest;
  `--changed` narrows pytest to files related to changes against `VERIFY_BASE` (core, integration
  and harness changes run everything); `--ci` runs both Home Assistant legs in uv venvs plus
  hassfest and HACS Docker checks and the monthly pin freshness check, returning exit 2
  (`INCOMPLETE`) if any leg is skipped. `scripts/guard` runs the real-path tests and checks
  changed integration lines are covered, failing closed; `scripts/delete_shipped_prereleases.ts`
  removes pre-releases shipped by a stable release. CI workflows run on push/pull request only
  (no scheduled/cron workflows) and releases are prepared on published releases; Dependabot
  updates only the `pytest-homeassistant` pin.
