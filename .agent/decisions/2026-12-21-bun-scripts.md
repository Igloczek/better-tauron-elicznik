# Decision: Bun + TypeScript project scripts

Date: 2026-12-21

All project scripts are written in Bun + TypeScript with zero third-party runtime dependencies
(built-ins only), following the playbook scripting standard: `scripts/verify` (modes `--full`
default, `--changed`, `--ci`), `scripts/guard` and `scripts/delete_shipped_prereleases.ts`, with
logic in importable modules under `scripts/lib/` and tests in `tests/scripts/` run by
`bun test`.

- No Python or shell script is added for project tooling; `scripts/verify` and `scripts/guard`
  are executable thin entrypoints with `#!/usr/bin/env bun`.
- `scripts/verify --full` runs `bun test tests/scripts`, oss checks (when `.agent/oss` is
  present), ruff, mypy and pytest. `--ci` runs both Home Assistant legs via uv venvs
  (`.venv` latest, `.venv-ha-min` minimum), hassfest and HACS in Docker, and the latest pin
  freshness check against PyPI; any skipped leg returns exit 2 (`INCOMPLETE`).
- `scripts/guard [BASE]` runs the real-path tests and verifies changed integration lines are
  covered by coverage JSON; it fails closed with exit 2 when it cannot run.
- `scripts/delete_shipped_prereleases.ts` takes a released tag, deletes shipped prereleases via
  `gh`, supports `--dry-run`, defaults repo to `Igloczek/better-tauron-elicznik` and always exits
  0 so release upload is never failed.
- No scheduled/cron workflows: CI runs on push/pull request (tests matrix, hassfest, HACS) and
  release on published releases; Dependabot updates only `pytest-homeassistant` daily.
