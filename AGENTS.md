# Agent guide

**The shared playbook in [`.agent/oss/`](.agent/oss/README.md) wins on everything it covers.**
Vendored byte for byte; never edit. Values in `.agent/oss.json`; only fork specifics here.

## North star

A user's TAURON eLicznik data keeps working through outages; failures say why and what to do in one click, nobody reads logs. Priorities ([ROADMAP.md](ROADMAP.md)): outage/maintenance/503 and session reliability; actionable UI (reauth, Repairs, stale values, not `unknown`); drop-in from Tauron AMIplus (same entity IDs and statistics); clear the upstream backlog ([TRIAGE.md](TRIAGE.md)); test-first, CI green, no scheduled CI.

## Fork and compatibility

- Hard fork of `PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus` v2.7.3 (`eff7c51`). Upstream is read-only: never push, tag, comment, react or run workflows there; never edit/delete `custom_components/tauron_amiplus/` or its files/data; no upstream tags. **Active differences** rows in [FORK.md](FORK.md) are preservation criteria.
- Domain `better_tauron_elicznik` installs beside `tauron_amiplus`. Keep config keys (`username`, `password`, `energy_meter_id`, `energy_meter_name`, `tariff`), options/defaults (`show_generation_sensors`, `show_balanced_sensors`, `show_balanced_year_sensors`, `show_12_months_sensors`, `show_configurable_sensors`, `show_configurable_sensors_date`, `store_statistics`), unique IDs `tauron-<meter_id>-<sensor_type>` (YAML adoption uses same), attributes, statistic IDs `tauron_importer:<meter_id>_<suffix>` (+`_zone_<zone_id>`), unit kWh, metadata prefix `Tauron AMIplus`. Preserved quirk: generation reading stays `SensorStateClass.TOTAL` (`state_class: total`; consumption `total_increasing`). No new options/entities/statistics without council.
- Services only in new domain: `better_tauron_elicznik.download_statistics`, `.clear_cache` (no old-domain aliases).
- Import/migration (`migration.py`): only from a non-loadable original entry after confirmation; copy data/options/session, disable original (`disabled_by=user`), move device/entities preserving IDs; never delete/edit original files/data. Rollback: deleting our imported entry restores registry ownership and re-enables the original. Legacy YAML imports via `config_per_platform`; `yaml_block` Repair shows redacted block/file/line; takeover waits until old platform unloaded and skips colliding unique IDs.
- Statistics single-writer guard: skip writes while enabled/loaded `tauron_amiplus`, active legacy YAML block or second `better_tauron_elicznik` covers meter (`statistics_conflict`); re-enabling original raises `original_conflict` and pauses stats.
- Out of scope: other distributors, billing/cost, dynamic pricing, Moj TAURON, cards; v1.1: [ROADMAP.md](ROADMAP.md).

## Public API (council first: [autonomy](.agent/oss/topics/autonomy.md))

Entry keys/options/defaults; entity unique IDs, states, attributes, `state_class`; statistic IDs, metadata, unit, zone suffixes; diagnostics shape; services/fields; Repairs IDs; flow steps/IDs; health codes. Promises in FORK.md.

## Privacy

Logs, diagnostics, reports, fixtures can carry passwords, usernames/emails, `PHPSESSID`/`ASP.NET_SessionId`, CSRF tokens, stored sessions, meter IDs/names, real consumption/generation, IPs/MACs/paths. Never put them in commits, fixtures, notes, commands or GitHub. Logging/exporting redacts; diagnostics are side-effect-free, omit bodies/URLs; tests inject sentinels. Fixtures are synthetic. Logs never print cookies, credentials or HTML bodies; use neutral aliases.

## Checks

```sh
uv python install 3.14 && uv venv -p 3.14 --managed-python .venv && uv pip install -p .venv -r requirements_test.txt
scripts/verify --changed   # script tests, oss checks, ruff, mypy, related pytest
scripts/verify --ci        # before EVERY push: both HA legs, hassfest, HACS
scripts/guard <base>       # before alpha (origin/master) and stable release (last tag)
```

- Only `verify: --ci passed` is green; `INCOMPLETE` (skipped leg or PyPI unreadable) is not. HA legs: latest `pytest-homeassistant==2026.12.2`, minimum `pytest-homeassistant-custom-component==0.13.363` (HA 2026.9.0), Python 3.14. If `--ci` flags the pin, bump it first and rebase.
- Scripts are Bun + TypeScript, zero third-party runtime deps (`scripts/verify`, `scripts/guard`, `scripts/delete_shipped_prereleases.ts`), tested with `bun test`. No scheduled/cron CI. Public HA APIs only (`tests/test_private_homeassistant_api.py`); fix types with narrowing. Sync manifest requirements with `requirements_test.txt`; minimum HA changes touch `hacs.json`, `requirements_test_min.txt`, tests, README. Red first; fake eLicznik, never real API/account/meter. Markdown-only docs go to `master` (README needs `--ci`). Host: never `docker system df` or Docker disk accounting; large scratch in `$TMPDIR`, not `/tmp`; delete big artifacts.

## Live Home Assistant (maintainer's gate)

Install side by side into `/config/custom_components/better_tauron_elicznik`. Never delete or break the existing `tauron_amiplus` entry/files. Never read, copy or print credentials, cookies, tokens, meter IDs, real consumption or PII into commands or reports. Leave no backup/temp files on HA. Check logs, diagnostics redaction, services and import/rollback. If eLicznik returns 503/maintenance, report ready-for-live-test and hold the public release/tag; release only after API recovery, live end-to-end pass and verification gate. Hold the `hacs/default` PR for the maintainer.

## Map

- Code/releases: [docs/architecture.md](docs/architecture.md), [RELEASING.md](RELEASING.md).
- [FORK.md](FORK.md), [ROADMAP.md](ROADMAP.md), [TRIAGE.md](TRIAGE.md), [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md), [README.md](README.md).
- Reporter help: [docs/FAQ.md](docs/FAQ.md) (generated from `.agent/oss.json`; never hand-edit), [docs/report-a-problem.md](docs/report-a-problem.md), [report-problem skill](.agents/skills/report-problem/SKILL.md) (manual redaction; no report CLI).
- Triage: [.github/triage.md](.github/triage.md). Memory: `.agent/knowledge/`, `.agent/decisions/` (public repo: no secrets/private data).
