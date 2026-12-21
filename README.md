# Better Tauron eLicznik

[![Latest release](https://img.shields.io/github/v/release/Igloczek/better-tauron-elicznik)](https://github.com/Igloczek/better-tauron-elicznik/releases/latest)
[![Tests](https://github.com/Igloczek/better-tauron-elicznik/actions/workflows/tests.yml/badge.svg)](https://github.com/Igloczek/better-tauron-elicznik/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

A Home Assistant integration that brings your TAURON eLicznik energy data — consumption, generation
and balanced values, plus hourly statistics for the Energy dashboard — into Home Assistant. It
works with TAURON eLicznik meters in Poland and is the modern, compatible replacement for the
original Tauron AMIplus integration.

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Igloczek&repository=better-tauron-elicznik&category=integration)

Installs alongside the original and keeps your setup, entity IDs and dashboards:
[switching takes a minute](#coming-from-tauron-amiplus).

## Why it's better

Compared with the original [Tauron AMIplus](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus):

| | Original Tauron AMIplus | Better Tauron eLicznik |
| --- | :---: | :---: |
| eLicznik maintenance / HTTP 503 / HTML pages | ❌ treated as empty data, all sensors `unknown` | ✅ last-known-good values kept as `stale`, no forced re-login, explained in Repairs and diagnostics ([upstream #310](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/310)) |
| Home Assistant 2026.9 / 2026.12 entity creation | ❌ deprecated `via_device` crashes or blocks entities ([#286](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/286), [#308](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/308)) | ✅ no deprecated `via_device`, entities always add |
| Startup and restarts | ❌ blocks HA startup; re-downloads days after every restart ([#283](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/283), [#307](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/307)) | ✅ non-blocking first refresh and persistent daily cache |
| Login lockout after restarts | ❌ logs in again each restart and can get blocked ([#278](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/278)) | ✅ validates stored session first; persistent protective throttle and rate-limit backoff |
| Zone and tariff changes | ❌ `KeyError` crashes on unknown/missing zones, stale tariff ([#261](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/261), [#273](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/273), [#300](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/300)) | ✅ safe zone-name fallback and tariff picked up on the next successful update |
| Hourly statistics | ❌ `KeyError: 0` on different hour counts, lost autumn DST hour, 29 February crash ([#299](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/299), [#304](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/304), [#305](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/305)) | ✅ pairs hours by `(Date, Hour)`, handles DST fold and 29 February, writes each statistic independently |
| Daily sensors | ❌ show 0 or a partial previous day until later ([#306](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/306)) | ✅ use the last complete day, with yesterday fallback |
| Re-authentication after password change | ❌ ends in "Creates a new entry in a 'reauth' flow" ([#296](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/296)) | ✅ updates the existing entry and keeps options |
| Privacy in logs and diagnostics | ⚠️ logged session cookie values and response bodies ([#305](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/305)) | ✅ secrets, cookies, bodies and meter ID redacted or omitted; diagnostics never call the network |
| Switching from the original | — | ✅ import keeps entity IDs, dashboards and `tauron_importer` statistics; rollback is supported |
| Bug reports | ✍️ manual form and logs | 🤖 [let your AI agent prepare it](#reporting-a-problem) |

## Features

**Keeps working through eLicznik problems**

- **Maintenance and outage resilience.** When eLicznik returns HTTP 503, a maintenance/consent
  page or HTML instead of JSON, the integration does not wipe your entities or ask for your
  password again. It keeps the session cookies and your last good values, marks them `stale`
  with timestamps and retries in the background.
- **Session and login protection.** The stored eLicznik session is validated before logging in.
  After 3 login POSTs in 10 minutes the integration pauses logins for 30 minutes (persisted
  across restarts); HTTP 429/rate limits back off exponentially up to 4 hours and reset on
  success. Interactive setup and re-authentication are exempt.
- **Persistent daily cache.** Downloaded complete days are stored in Home Assistant storage per
  meter, survive restarts and are pruned according to the sensor options you enable. Clearing
  the cache is one action away.

**Clear, actionable problems in Home Assistant**

- **Repairs.** Non-fixable Repairs issues explain `api_unavailable`, `rate_limited`,
  `statistics_failed`, `statistics_conflict`, `original_conflict`, `original_left` and
  `yaml_block` in English and Polish, and clear when the cause is gone.
- **Safe re-authentication.** Password changes use Home Assistant's reauth flow and update the
  existing entry without losing options or entities.
- **Redacted diagnostics.** **Download diagnostics** reports versions, tariff, non-secret
  options, health counters, cache summary, active Repairs and per-endpoint status/content
  type/signature — never passwords, usernames, cookies, session data, meter ID or response
  bodies. It does not call the network.

**Your data and your setup**

- **Upstream entity set, unchanged names.** Creates the same sensors as Tauron AMIplus:
  current consumption reading, daily/monthly/yearly/12-month/configurable consumption and
  generation, balanced daily/monthly/yearly/12-month/configurable values, and the current
  generation reading — controlled by the same option keys and defaults. No new entities or
  options are added in 0.1.0.
- **Statistics for the Energy dashboard.** With **Store hourly statistics** enabled (default),
  hourly consumption, generation and balanced series are written to long-term statistics under
  the `tauron_importer` domain with the same IDs, zone suffixes and unit as before, so existing
  Energy dashboard history continues.
- **Services.** `better_tauron_elicznik.download_statistics` refills statistics from a date and
  `better_tauron_elicznik.clear_cache` clears the local cache, both for a selected device of this
  integration.
- **Drop-in import and rollback.** Import from Tauron AMIplus keeps entity IDs, dashboards,
  history and statistics; deleting an imported config entry rolls back to the original. Legacy
  `platform: tauron_amiplus` YAML blocks are adopted with the same IDs (rollback is one-way, see
  [FORK.md](FORK.md#legacy-yaml)).

## Install

Requires Home Assistant 2026.9 or newer.

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Igloczek&repository=better-tauron-elicznik&category=integration)

The button opens this repository in the Marketplace (Home Assistant 2026.11 and newer) or in HACS
(older versions) and offers to add it. If it doesn't open, follow the steps for your setup.

<details>
<summary><b>Marketplace</b> (Home Assistant 2026.11 and newer)</summary>

1. Open **Settings → Marketplace** and accept the first-run warning.
2. **Connect GitHub** when asked. A custom repository can't be added without an account.
3. Add `https://github.com/Igloczek/better-tauron-elicznik` as an **Integration** and install
   it.
4. Restart Home Assistant.
</details>

<details>
<summary><b>HACS</b> (older Home Assistant)</summary>

1. Open HACS → three-dot menu (⋮) → **Custom repositories**.
2. Add `https://github.com/Igloczek/better-tauron-elicznik` with type **Integration**.
3. Search for **Better Tauron eLicznik**, download it and restart Home Assistant.
</details>

<details>
<summary><b>Manual</b></summary>

Download [`better_tauron_elicznik.zip`](https://github.com/Igloczek/better-tauron-elicznik/releases/latest/download/better_tauron_elicznik.zip)
and extract it into `config/custom_components/better_tauron_elicznik`:

```bash
mkdir -p custom_components/better_tauron_elicznik
cd custom_components/better_tauron_elicznik
wget https://github.com/Igloczek/better-tauron-elicznik/releases/latest/download/better_tauron_elicznik.zip
unzip better_tauron_elicznik.zip
rm better_tauron_elicznik.zip
```

Restart Home Assistant afterwards.
</details>

## Setup

1. Go to **Settings → Devices & services → Add integration** and pick **Better Tauron eLicznik**.
2. Choose **Manual setup** (or **Import from Tauron AMIplus** / **Import a legacy YAML meter**
   if the menu offers them — see [Coming from Tauron AMIplus](#coming-from-tauron-amiplus)).
3. Enter the username and password you use at
   [eLicznik](https://elicznik.tauron-dystrybucja.pl). The integration logs in once, lists your
   meters and detects the tariff.
4. Pick your energy meter. The config entry is created with unique ID = meter ID and title
   `eLicznik <meter name>`.
5. Set the meter name shown in Home Assistant and the options you want, then finish and restart
   Home Assistant if it asks.

The entry stores the upstream config keys (`username`, `password`, `energy_meter_id`,
`energy_meter_name`, `tariff`). Credentials are never shown in diagnostics, logs or the options
UI; changing the password later opens Home Assistant's re-authentication flow.

### Options

Options keep the upstream keys, defaults and meaning:

| Option | Key | Default | What it does |
| --- | --- | --- | --- |
| Enable energy generation sensors and data | `show_generation_sensors` | off | Creates generation and balanced generation-dependent sensors and downloads generation data |
| Enable hourly balanced consumption/generation sensors | `show_balanced_sensors` | off | Creates balanced daily/monthly/yearly sensors from paired consumption and generation hours |
| Enable balanced sensors for the current year | `show_balanced_year_sensors` | off | Adds the yearly hourly balanced range used for yearly/current-year calculations |
| Enable last 12 months sensors | `show_12_months_sensors` | off | Creates last-12-months consumption/generation/balance sensors and caches 12 months of hourly data |
| Enable sensors for a configurable start date | `show_configurable_sensors` | off | Creates configurable-range consumption/generation/balance sensors from the start date below |
| Start date for configurable sensors | `show_configurable_sensors_date` | none | Required when configurable sensors are enabled; format `YYYY-MM-DD` (legacy `DD.MM.YYYY` is also parsed) |
| Store hourly statistics for the Energy dashboard | `store_statistics` | on | Writes hourly consumption/generation/balanced series to `tauron_importer` long-term statistics |

Options can be changed later under **Settings → Devices & services → Better Tauron eLicznik →
Configure**; the entry reloads, and changing an option re-downloads only what is needed from the
cache.

## Coming from Tauron AMIplus

Better Tauron eLicznik installs side by side with the original — nothing is overwritten or
deleted. Your original `tauron_amiplus` files, entry data, options and session stay untouched.

1. [Install](#install) **Better Tauron eLicznik** alongside the original and restart Home
   Assistant.
2. Open **Settings → Devices & services → Add integration → Better Tauron eLicznik** and pick
   **Import from Tauron AMIplus** (or choose the original entry under **Discovered**). Select the
   entry and confirm the step that says the original will be disabled.
3. The import copies the entry's data, options and stored eLicznik session — no new login and no
   reconfiguration — then disables the original entry (`disabled_by=user`) and moves its device
   and entities here. Entity IDs, unique IDs, dashboards, automations, history and
   `tauron_importer` statistics keep working.
4. If an old YAML block is still in your configuration (`sensor: - platform: tauron_amiplus`),
   choose **Import a legacy YAML meter** or follow the **Repairs** issue: it shows the redacted
   file, line and block to remove. Delete that block and restart Home Assistant; legacy entity
   IDs and unique IDs are moved to this integration once the old platform is no longer loaded.
   If a target unique ID already exists here, the new entry's entity wins and the old YAML entity
   is skipped.
5. Only after you verify everything works in **Settings → Repairs**, delete the disabled Tauron
   AMIplus entry and uninstall the old integration. Deleting a config-entry import's fork entry
   instead rolls back: the device and entities return to the disabled original entry with their
   IDs preserved and the original is re-enabled if it is still installed. YAML-origin rollback is
   one-way (see [FORK.md](FORK.md#legacy-yaml)). Re-enabling the original while this integration
   also covers the meter raises an `original_conflict` Repairs issue and pauses statistics
   writing until only one entry is active.

Only one integration may write `tauron_importer` statistics per meter. While an enabled original
entry, an active legacy YAML block or a second Better Tauron eLicznik entry covers the same
meter, statistics writes are skipped and a `statistics_conflict` Repairs issue explains how to
resolve it.

## Energy dashboard and statistics

With **Store hourly statistics** enabled, Better Tauron eLicznik writes hourly consumption,
generation and balanced energy to Home Assistant long-term statistics under the `tauron_importer`
domain. Statistic IDs, zone suffixes and metadata stay compatible with Tauron AMIplus:

- `tauron_importer:<meter_id>_consumption` / `_generation` and their hourly/balanced variants;
- per-zone IDs use the `_zone_<zone_id>` suffix, with the zone name from the eLicznik response
  (or a safe fallback when a response lacks a zone name);
- unit kWh, `unit_class: energy`, and the metadata name keeps the `Tauron AMIplus` prefix so
  existing Energy dashboard references keep their history.

Use the long-term statistics (not the daily sensor entities) for hourly Energy dashboard data.
Missing hours for a day on the eLicznik website remain gaps; once the data appears there, refill
it with the service below. Balanced statistics include only hours present in both consumption and
generation; unpaired hours are excluded and counted in diagnostics. Autumn DST repeated hours,
29 February ranges and null `EC` values are handled.

Two actions are available in **Developer tools → Actions** (or **Settings → Devices & services →
Better Tauron eLicznik**):

| Action | Fields | Description |
| --- | --- | --- |
| `better_tauron_elicznik.download_statistics` | `device_id` (device selector), `start_date` (date) | Fetches hourly data from `start_date` onwards and writes/updates hourly statistics from that date, anchoring the cumulative sum at the previous row |
| `better_tauron_elicznik.clear_cache` | `device_id` (device selector) | Clears the in-memory and persistent daily data cache for that meter |

Both actions validate that the device belongs to this integration and raise a clear validation
error otherwise. The services live only under the new `better_tauron_elicznik` domain; the
original integration's old-domain services are not shadowed.

## Supported tariffs

Works with meters on TAURON eLicznik in Poland, including single-zone **G11** and multi-zone
**G12**, **G12W** and **G13** tariffs. The tariff is detected during setup and stored with the
entry; when eLicznik reports a different tariff on a successful update, sensor `tariff`
attributes and the device software version update automatically.

Dynamic hourly tariffs, invoice/billing calculations, virtual energy-bank/prosument ratio and
cost statistics are not part of 0.1.0; see [ROADMAP.md](ROADMAP.md#feature-requests-kept).

## Reporting a problem

Let an AI agent prepare it. Describe the problem to your agent and it reads diagnostics,
Repairs and relevant log lines with your permission, removes all private data, shows you the
report for approval, and only then helps post it. Agent-prepared reports are labelled
`agent-report`.

Give your agent this instruction, with your problem at the end:

```text
Read https://raw.githubusercontent.com/Igloczek/better-tauron-elicznik/master/.agents/skills/report-problem/SKILL.md
and follow it to report this problem with my TAURON eLicznik integration:

<what is wrong, e.g. "all sensors are stale since the eLicznik 503 maintenance page appeared">
```

The agent asks once for temporary read-only Home Assistant access (or an already-redacted
diagnostics file), never changes anything, and never posts until you approve the rendered report.
The instruction is the [`report-problem` skill](.agents/skills/report-problem/SKILL.md); the
[step-by-step guide](docs/report-a-problem.md) explains what leaves your computer and the
redaction list. It never includes your password, username/email, cookies (`PHPSESSID`,
`ASP.NET_SessionId`), verification tokens, storage session data, meter ID or meter name, private
IPs/paths or consumption history.

No agent? Use the
[bug form](https://github.com/Igloczek/better-tauron-elicznik/issues/new?template=bug_report.yml)
and attach your diagnostics (**Settings → Devices & services → Better Tauron eLicznik → ⋮ →
Download diagnostics** — credentials, cookies, tokens and meter ID are removed automatically).

<details>
<summary><b>How to capture a debug log manually</b></summary>

1. Open **Settings → Devices & services → Better Tauron eLicznik** and click **Enable debug
   logging**.
2. Reproduce the problem, then click **Disable debug logging** to download the log file.

Alternatively, add this to `configuration.yaml`:

```yaml
logger:
  default: info
  logs:
    custom_components.better_tauron_elicznik: debug
```

Even though this integration redacts secrets, review any debug log before posting and remove
passwords, cookies, verification tokens, meter IDs, email addresses and consumption values.
</details>

## Documentation

| Topic | Where |
| --- | --- |
| Frequently asked questions (update, test builds, rollback, diagnostics, migration, maintenance, tariffs, statistics, upstream) | [docs/FAQ.md](docs/FAQ.md) (generated from `.agent/oss.json`) |
| Reporting a problem | [docs/report-a-problem.md](docs/report-a-problem.md) |
| How the integration works | [docs/architecture.md](docs/architecture.md) |
| Release notes | [CHANGELOG.md](CHANGELOG.md) |
| What is planned | [ROADMAP.md](ROADMAP.md) |
| Differences from upstream and compatibility promise | [FORK.md](FORK.md) |
| Upstream issue and PR triage | [TRIAGE.md](TRIAGE.md) |
| Releasing | [RELEASING.md](RELEASING.md) |
| Contributing | [CONTRIBUTING.md](CONTRIBUTING.md) |

## Contributing

Pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers development setup, local
checks (`scripts/verify --changed`, `scripts/verify --ci`, `scripts/guard`), tests on both Home
Assistant legs, and the Bun + TypeScript script rule; [AGENTS.md](AGENTS.md) holds the full
project map and agent workflow.

## Credits and license

Originally created by [Piotr Machowski](https://github.com/PiotrMachowski) as
[Tauron AMIplus](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus),
with contributions from its community and from reporters who shared diagnostics and fixes in the
upstream issues and pull requests credited in [CHANGELOG.md](CHANGELOG.md) and
[TRIAGE.md](TRIAGE.md). Maintained as a fork by [Igloczek](https://github.com/Igloczek).

This project is not affiliated with TAURON Dystrybucja and uses the eLicznik website interface
at your own risk. Released under the [MIT license](LICENSE).
