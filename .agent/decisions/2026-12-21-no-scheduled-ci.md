# Decision: no scheduled/cron CI

Date: 2026-12-21

This repository has no scheduled (`on: schedule`/cron) GitHub Actions workflows.

- `tests.yml`, `hacs.yaml` and `hassfest.yaml` run on push to `master` and pull requests.
- `release.yaml` runs only on `release: [published]`, tests the tagged commit, sets the manifest
  version, attaches `better_tauron_elicznik.zip` and prunes shipped pre-releases.
- Dependabot checks pip daily and allows only `pytest-homeassistant` (the latest Home Assistant
  test plugin pin), so the monthly pin stays current; minimum pins are updated manually with the
  supported Home Assistant version in `hacs.json`, README and tests together.
- No upstream automerge/dev workflow, no installs-chart cron; any occasional maintenance runs by
  hand or through the oss-autopilot weekly maintenance program.
