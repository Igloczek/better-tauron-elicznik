# Roadmap

What this fork plans to work on next. The current state is described in the [README](README.md);
released changes are in [CHANGELOG.md](CHANGELOG.md); the differences from upstream in
[FORK.md](FORK.md); every open upstream issue and pull request is classified in
[TRIAGE.md](TRIAGE.md).

## How to propose work

Open an issue on the [fork tracker](https://github.com/Igloczek/better-tauron-elicznik/issues)
with the integration and Home Assistant versions, tariff, enabled options and the redacted
diagnostics file (never credentials, cookies, a full meter ID or consumption history). A change
is planned when it can be proven: by a test with synthetic or scrubbed eLicznik fixtures, or by
someone confirming a pre-release on their meter. Wrong or incomplete reports are answered with
the [FAQ](docs/FAQ.md) or a diagnostics request instead of a fix. See
[CONTRIBUTING.md](CONTRIBUTING.md) for the workflow and checks.

## In progress

- **0.1.0 — drop-in modern replacement for Tauron AMIplus.** The code, tests and documentation
  are in place. The stable tag and public release are held while eLicznik returns its HTTP 503
  maintenance page: release only after eLicznik recovers, the live Home Assistant end-to-end
  check passes and [RELEASING.md](RELEASING.md)'s gate is satisfied.
- **Live verification of zone labels.** G13/G12W zone names from eLicznik responses (#274, #287)
  and the outage handling (#310) are implemented and tested locally; they still need one real
  live reading once the service is back.
- **Reporter diagnostics for #281 and #292.** Both reports have no logs or diagnostics yet; ask
  for the one-click diagnostics file and reproduce on Home Assistant 2026.9 or newer before
  deciding whether a code change is needed.

## Next, in order

Ranked by the north star: reliability during eLicznik outages first, then actionable failures,
then drop-in migration, then clearing the upstream backlog.

1. **Finish the 0.1.0 live release gate** when eLicznik returns: verify installation side by
   side with `tauron_amiplus`, 503 handling, diagnostics redaction, import and rollback, then
   tag `v0.1.0`. Open the HACS default repository pull request only when the maintainer decides.
2. **1.1.0 features deferred from 0.1.0** (each needs a public-API review before implementation
   because it adds options, entities or statistics):
   - per-zone G12/G12W/G13 sensors (upstream #303);
   - configurable prosument ratio for a virtual energy bank (upstream PR #295, #206, #178);
   - optional energy cost statistics (upstream PR #282, #213);
   - reactive power and net-billing sensors (upstream PR #294).
3. **Confirm G13/G12W zone names on live data** (#274, #287) and close or adjust the matching
   rows in [TRIAGE.md](TRIAGE.md).
4. **Ask #281/#292 reporters for diagnostics** and fix if reproducible on 2026.9+.

### Code health, in order

- **Keep the two Home Assistant legs green**: newest stable (`pytest-homeassistant`) and
  minimum 2026.9.0 (`pytest-homeassistant-custom-component`), Python 3.14, ruff and mypy, with
  no scheduled CI and a daily Dependabot bump only for `pytest-homeassistant`.
- **Keep `AGENTS.md` under the playbook cap** and the shared `.agent/oss/` playbook vendored
  byte for byte.
- **Keep the statistics single-writer guard and migration/rollback tests** covering every entry
  shape; every new option or statistic needs the compatibility note in FORK.md updated.
- **Review upstream deprecations** (Home Assistant core, ConfigEntry, Repairs, RestoreEntity,
  recorder statistics) and remove any deprecated pattern before it becomes fatal.

## Since 0.1.0

0.1.0 is the first fork release (prepared 2026-12-21). Its changes are listed in
[CHANGELOG.md](CHANGELOG.md): modern integration layout, import and rollback from Tauron AMIplus,
YAML adoption, outage and maintenance handling, persistent cache, non-blocking startup,
statistics fixes, redacted diagnostics, Repairs and Bun/TypeScript checks. Public tagging is
gated on the live check described in **In progress**.

## Later

- **History import for statistics ranges** only if eLicznik offers a reliable bulk endpoint;
  today a manual `download_statistics` call covers gaps.
- **Additional zone/statistic metadata** after the per-zone sensor shape is decided in 1.1.0.
- **Ecosystem cost template examples** in the FAQ for users who combine `tauron_importer`
  statistics with a tariff/price integration instead of adding cost statistics to this
  integration.

## Feature requests kept

These are worth doing but deliberately out of 0.1.0. Each changes the public API and therefore
needs a design review, compatibility notes and tests before it ships.

- **Per-zone sensors (upstream #303).** Intended shape: opt-in sensors (or attributes) exposing
  the T1/peak and T2/off-peak consumption and generation already present in balanced sensor
  attributes and zone statistics, for use by Polish Energy Prices and similar tools. Deferred to
  1.1.0 to keep 0.1.0's entity set identical to upstream.
- **Configurable prosument ratio (upstream PR #295, #206, #178).** Intended shape: an option for
  the 0.8/0.7/1.0 ratio and a virtual energy-bank entity calculated from balanced data. Deferred
  to 1.1.0; the ratio can be applied in templates today.
- **Energy cost statistics (upstream PR #282, #213).** Intended shape: opt-in cost statistics
  derived from a price entity or fixed price. Deferred to 1.1.0 because it adds new options and
  long-term statistics; Home Assistant's Energy dashboard does not calculate cost from imported
  statistics.
- **Reactive power and net-billing sensors (upstream PR #294).** Intended shape: extra sensors
  from eLicznik's reactive/`type` endpoints, after confirming the undocumented responses on live
  data. Deferred to 1.1.0.

## Not planned

- Scraping TAURON billing/portal payments or calculating invoices inside the integration.
- Built-in dynamic hourly pricing/tariff schedules; use a dedicated price integration and the
  Energy dashboard or templates.
- Moj TAURON payment balances (`moj_tauron`).
- Support for other Polish distributors' meters or local meter reading hardware.
- Writes to upstream repositories, upstream tags or an automated pull request to HACS default;
  those stay manual by the maintainer.
