# Fork scope and upstream differences

This repository is Igloczek's hard fork of
[PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus),
published as **Better Tauron eLicznik**. It started from upstream v2.7.3 (`eff7c51`) and keeps a
clean Home Assistant integration for TAURON eLicznik meters while preserving the setup, entity and
statistics history of Tauron AMIplus users. Upstream is read-only for this fork; planned work is in
[ROADMAP.md](ROADMAP.md), released changes in [CHANGELOG.md](CHANGELOG.md), and every upstream item
is classified in [TRIAGE.md](TRIAGE.md).

## Branches

- `master` is the fork's only development branch. The upstream snapshot is `eff7c51` (v2.7.3,
  2026-05-28).
- Upstream branches (`dev`, `master` there, feature branches) are never targets of a push. The
  fork has no inherited upstream tags.
- The integration lives in `custom_components/better_tauron_elicznik/`; the original
  `custom_components/tauron_amiplus/` directory is not shipped here and is never modified by this
  fork.

## Compatibility

The fork has its own domain, `better_tauron_elicznik` (folder
`custom_components/better_tauron_elicznik`, release asset `better_tauron_elicznik.zip`), so it
installs side by side with the original `tauron_amiplus` integration in Home Assistant 2026.9 or
newer. The compatibility surface is deliberately conservative:

- **Config entry keys** keep the upstream names: `username`, `password`, `energy_meter_id`,
  `energy_meter_name`, `tariff`. The entry title stays `eLicznik <energy_meter_name>`.
- **Option keys** and defaults keep the upstream names: `show_generation_sensors`,
  `show_balanced_sensors`, `show_balanced_year_sensors`, `show_12_months_sensors`,
  `show_configurable_sensors`, `show_configurable_sensors_date`, `store_statistics`. No new public
  options, entities, attributes or statistics are added in 0.1.0.
- **Sensor entity unique IDs** keep the upstream shape `tauron-<meter_id>-<sensor_type>` for
  UI entries and the equivalent YAML entity form; during YAML adoption they are retargeted to the
  same IDs under the new entry. Device and entity registry IDs stay registered through migration.
- **Statistics** keep the `tauron_importer` domain and statistic IDs
  `tauron_importer:<meter_id>_<suffix>` (plus `_zone_<zone_id>` suffixes for zone series), the
  kWh unit and `energy` unit class. The statistic metadata name keeps the upstream
  `Tauron AMIplus` prefix so existing Energy dashboard history continues seamlessly.
- **Sensor metadata** keeps upstream names, device classes and units. **Preserved quirk:**
  generation reading keeps `state_class: total` while consumption reading and the other cumulative
  sensors keep their upstream values (consumption reading `total_increasing`). This is
  intentional compatibility, not an oversight.
- **Sensor attributes** keep the upstream shapes: `tariff`, `date`/`data_range`,
  `sum_consumption`, `sum_generation`, per-zone `<zone>_consumption` and `<zone>_generation`.
- **Services** are registered only under the new domain:
  `better_tauron_elicznik.download_statistics` (`device_id`, `start_date`) and
  `better_tauron_elicznik.clear_cache` (`device_id`). There are no old-domain aliases, which would
  shadow the original integration's services when both are installed.
- **Importing from the original** (`migration.py`) copies the entry data, options and stored
  eLicznik session, confirms with the user, creates this fork's entry with `unique_id` equal to the
  meter ID, then disables (`disabled_by=user`) the original entry and moves its device and
  entities. Entity IDs and unique IDs are preserved, including for YAML-originated entities.
  Only an original entry that cannot still load is taken over, and the original's data, options
  and storage files are never edited or deleted.
- **Rollback:** for an imported config-entry original, deleting the fork entry gives the device
  and entities back to the still-disabled original entry (registry ownership is restored, IDs are
  preserved, and the original is re-enabled when installed). For YAML-origin rows adopted from an
  unloaded legacy YAML platform, rollback is one-way: deleting the fork entry removes its adopted
  rows, and re-adding the YAML block recreates the original YAML entities. Re-enabling the original
  while this fork still covers the same meter is detected and reported (`original_conflict`);
  statistics writing pauses until there is one writer.
- **Statistics single-writer guard:** no statistics are written while an enabled/loaded
  `tauron_amiplus` entry, an active legacy YAML platform/block, or a second
  `better_tauron_elicznik` entry covers the same meter. A non-fixable Repair
  (`statistics_conflict`) explains the conflict and clears when only one writer remains.
- **Legacy YAML:** a `sensor:` block with `platform: tauron_amiplus` is detected at setup; the
  import flow prefills credentials and infers options from `monitored_variables` with
  `store_statistics` enabled. A non-fixable Repair (`yaml_block`) shows the redacted file/line
  block to remove and restart. Registry rows from an unloaded legacy YAML platform (platform
  `tauron_amiplus`, no config entry, unique IDs `tauron-yaml-<meter>-<type>`) are moved to the new
  entry with unique IDs `tauron-<meter>-<type>` and their entity IDs preserved. Adoption waits
  until the old YAML platform's loaded entities are gone and retries on later setups while the
  Repair stays open; if a target unique ID already exists, the new entry's entity wins and the old
  YAML row is skipped. YAML-origin rollback on deleting the fork entry is one-way (see above).

See [README.md](README.md#coming-from-tauron-amiplus) for the user-facing migration steps.

## Versioning

The fork numbers its own releases, starting at `v0.1.0`, and carries only its own `vX.Y.Z` tags;
the upstream tags were not imported and never return. Refer to upstream versions by commit or
release name (for example v2.7.3 is `eff7c51`). Never run `git push --tags`; tags are pushed by
name only after the [RELEASING.md](RELEASING.md) gate passes. Upstream never receives writes,
comments, reactions or workflow runs.

## Upstream snapshot

- Upstream baseline: `eff7c51` (v2.7.3, 2026-05-28), reviewed on 2026-12-21 together with all 26
  open issues and 8 open pull requests.
- Upstream open pull requests are either ported with tests or classified in
  [TRIAGE.md](TRIAGE.md); [ROADMAP.md](ROADMAP.md) ranks remaining work.
- Refresh this snapshot in the same change as an upstream review or import. Recompute differences
  with `git log --left-right --cherry-pick --oneline upstream/master...master` (after reading
  upstream through a read-only remote).

## Active differences

Each row is a preservation criterion for an upstream review or import. Every row must remain
covered by tests or the live release gate named in the table.

| Area | Behaviour in this fork | Why / proof |
| --- | --- | --- |
| <a id="project-identity"></a>Project identity | Domain `better_tauron_elicznik`, manifest and HACS name **Better Tauron eLicznik**, fork `codeowners`, documentation and issue tracker, own `brand/icon.png` and `brand/icon@2x.png`. Home Assistant 2026.9.0 or newer. | Installs next to the original without collision and has its own tracker; metadata tests and hassfest/HACS checks in `scripts/verify --ci`. |
| <a id="import-from-original"></a>Import from the original | Menu and discovery import copies data/options/session, disables the original only after confirmation, moves device and entities with their IDs; rollback by deleting the fork entry restores ownership and re-enables the original; `original_conflict` pauses statistics. | Switching must not cost users their setup, entity IDs, dashboards or history. Covered by `tests/test_migration.py` and the live release gate. |
| <a id="statistics-single-writer"></a>Statistics single writer | Writes to `tauron_importer` skip while an enabled original entry, active legacy YAML block or second fork entry covers the same meter; `statistics_conflict` Repair explains and clears. | Duplicate statistics corrupt long-term history; covered by statistics/conflict tests and diagnostics. |
| <a id="legacy-yaml"></a>Legacy YAML | `config_per_platform` shim imports `platform: tauron_amiplus` sensor blocks; `yaml_block` Repair shows the redacted block/file/line; takeover waits until the old platform is not loaded and skips a colliding unique ID. | Upstream users keep YAML setups without crashes or duplicate entities; covered by migration/YAML tests. |
| <a id="outage-and-maintenance-behaviour"></a>Outage and maintenance behaviour | HTTP 502/503/504, `/redirect_pwl`, maintenance/consent/login HTML and invalid JSON are typed failures, not logins. Cookies and last good data are kept; entities show last-known-good values as `stale` with timestamps; retries resume automatically. | Upstream turned every HTML page into empty/unknown sensors and could force reauth (upstream #310); covered by client/coordinator/sensor tests and live 503 gate. |
| <a id="session-restore-and-login-throttle"></a>Session restore and login throttle | Stored session is validated before login; cookies are preserved during maintenance and cleared only when invalid. A persisted throttle pauses after 3 login POSTs in 10 minutes for 30 minutes; rate limits back off 30 minutes doubling to 4 hours, reset on success. Interactive config/reauth flows are exempt. No fixed startup delay or jitter. | Restarts and retries must not trigger TAURON login lockout (upstream #278, #209); pure throttle decisions and client tests. |
| <a id="persistent-daily-cache-and-cut-off"></a>Persistent daily cache and cut-off | Downloaded complete days are stored in a meter-bound Home Assistant `Store`, tolerated when corrupt, pruned to the configured sensor range (default last 32 days; 12-month, yearly and configurable ranges extend it). Clearable by service. | Full-year refreshes after every restart timed out Home Assistant (upstream #283, #307, PR #301); cache tests cover corruption, persistence and cut-off. |
| <a id="non-blocking-setup"></a>Non-blocking setup | `async_setup_entry` registers services once, forwards the sensor platform with `update_before_add=False` and starts the first refresh as a background task; the entry returns immediately. | Upstream blocked start-up on the first download (upstream #283, PR #301); timing tests assert non-blocking behaviour. |
| <a id="repairs-and-reauth"></a>Repairs and reauth | Non-fixable Repairs for `api_unavailable`, `rate_limited`, `statistics_failed`, `yaml_block`, `original_left`, `statistics_conflict` and `original_conflict`; authentication failures use Home Assistant reauth (`ConfigEntryAuthFailed`), and reauth updates the existing entry preserving options. | Upstream only logged errors or crashed reauth with "Creates a new entry in a 'reauth' flow" (upstream #296); localization parity and flow tests. |
| <a id="security-hardening"></a>Security hardening | Login form actions and redirects must be HTTPS on exact allowlisted TAURON hosts; credential POST bodies are never resent cross-origin or after method-changing redirects; responses are size-capped; HTML parsing is linear and bounded; secrets/cookies/meter IDs never reach logs, diagnostics, attributes or cache files (cache uses a meter hash). | Defensive protection of credentials and HA installs against hostile HTML/redirects, response abuse and accidental data leaks; covered by `tests/test_security.py`, Ruff `S` rules and `SECURITY.md`. |
| <a id="diagnostics-and-privacy"></a>Diagnostics and privacy | Diagnostics are side-effect-free (no network/client call), include versions, tariff, non-secret options, health counters, cache summary, active repairs, data availability and per-endpoint status/content-type/signature. Passwords, usernames, meter IDs/names, cookies, tokens, session stores, URLs and response bodies are redacted or omitted. Logs never include credentials, cookies or response bodies. | Diagnostics and debug logs end up in public issues; tests inject secret sentinels and assert absence (upstream #305). |
| <a id="zones-tariffs-and-sensor-availability"></a>Zones, tariffs and sensor availability | Zone names come from each response with a fallback name when a zone is missing; unknown zones never raise `KeyError`; the tariff is compared on each successful update, updating sensor attributes and device registry `sw_version` once. Entities keep last values as `stale` during failures and are only `unavailable` before any value exists. | Upstream crashed balanced/statistics updates on unknown zones and stale tariffs (upstream #261, #273, #290, #300, PR #293, closed PRs #265/#256); sensor/coordinator tests. |
| <a id="statistics-correctness"></a>Statistics correctness | Hourly statistics keep upstream IDs/metadata and handle autumn DST `fold=1`, 29 February (`28 Feb` prior year), null/missing `EC` values, empty datasets (skipped) and balanced series only for hours present in both consumption and generation (unpaired hours excluded and counted in diagnostics). Each statistic is written in isolation. | Upstream crashed or lost an hour in long-term statistics (upstream #299, PR #304, PR #305, closed PRs #250/#257); statistics tests. |
| <a id="last-complete-day"></a>Last complete day | Daily sensors use the last day whose hourly entries are all complete, up to 7 days back, using the same day for consumption and generation when balanced sensors need it; if none is complete they fall back to yesterday. | Upstream daily sensors showed 0 or partial values until later (upstream PR #306); client and sensor tests. |
| <a id="no-deprecated-via-device"></a>No deprecated `via_device` | Device info has no `via_device` parameter; device is linked through the config entry only. | Home Assistant 2026.9/2026.12 aborts entity creation with `MissingIntegrationFrame` otherwise (upstream #286, #291, #298, #308, PR #289/#293). |
| <a id="services-in-the-new-domain"></a>Services in the new domain | Only `better_tauron_elicznik.download_statistics` and `better_tauron_elicznik.clear_cache`; `device_id` is validated as a device of this integration with `ServiceValidationError`; clear_cache clears memory and persistent cache. | Avoids shadowing the original's services and avoids writing the original's cache/statistics; service tests. |
| <a id="bun--typescript-scripts-and-ci"></a>Bun + TypeScript scripts and CI | `scripts/verify` (`--full`, `--changed`, `--ci`), `scripts/guard` and `scripts/delete_shipped_prereleases.ts` are Bun + TypeScript with zero runtime dependencies. CI runs PR/push only (tests on latest 2026.12.2 and minimum 2026.9.0 legs, hassfest, HACS) and release on published releases; no scheduled/cron workflows. | The playbook standard; script tests and workflow coverage checks. |
| <a id="fork-release-gate"></a>Fork release gate | Fork-only tags from `v0.1.0`; stable releases require live Home Assistant end-to-end verification and are held while eLicznik returns maintenance/503. The HACS default repository PR is held for the maintainer; upstream is never written to. | Real API failures are otherwise invisible to unit tests; [RELEASING.md](RELEASING.md). |

## Upstream sync preservation contract

- Read upstream changes through a read-only remote; never push, comment, react or run workflows
  upstream. Cherry-pick upstream commits with `git cherry-pick -x` or reimplement them with tests
  in this fork's flat module layout.
- Every **Active differences** row is a preservation criterion: a sync or port must keep its
  behaviour and its tests passing (`scripts/verify --ci`, `scripts/guard`). Any deliberate change
  to a row updates FORK.md, TRIAGE.md and the relevant tests in the same commit.
- Upstream items not ported stay listed with a status and reason in [TRIAGE.md](TRIAGE.md); a port
  moves its row to *fixed in fork* and is credited in [CHANGELOG.md](CHANGELOG.md).
- Do not import upstream's GitHub Actions, donation links, upstream tags or unpublished code
  without a reviewed port.

## Superseded differences

These upstream pull requests are superseded by code in this fork (implemented with tests rather
than cherry-picked): open PRs
[#293](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/293)
(zone KeyError + `via_device`), 
[#301](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/301)
(non-blocking startup, persistent cache, cut-off),
[#304](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/304)
(DST fold),
[#305](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/305)
(29 February and cookie logging) and
[#306](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/306)
(last complete day); closed upstream PRs
[#250](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/250),
[#256](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/256),
[#257](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/257),
[#265](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/265)
and
[#289](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/289)
(null `EC`, missing zones, deprecated `via_device`). Feature PRs #282, #294, #295 and #303 are
deferred, not superseded; see [ROADMAP.md](ROADMAP.md#feature-requests-kept).

## Scope boundaries

- This repository is a custom integration for Home Assistant; it is not part of Home Assistant
  Core and does not depend on unpublished APIs.
- Not in 0.1.0: per-zone sensors, reactive power / net-billing sensors, cost statistics, virtual
  energy-bank/prosument ratio entities, dynamic tariffs, billing calculations, Moj TAURON
  payments, other distributors' portals. See [ROADMAP.md](ROADMAP.md).
- No web UI, custom dashboard card, scraping of billing portals, or writing to TAURON services
  beyond the normal eLicznik login and data requests.

## Importing from upstream

1. Fetch the upstream repository read-only (for example an `upstream` remote with push disabled
   and `tagOpt --no-tags`).
2. Read `TRIAGE.md` and the relevant files; compare with the current fork modules.
3. Port the smallest change with a failing test first (fixtures synthetic or scrubbed, never
   real credentials, cookies, meter IDs or consumption data).
4. Update `FORK.md` if a difference changes, `TRIAGE.md` for the upstream item, and
   `CHANGELOG.md` when it ships. Never write anything to upstream.
