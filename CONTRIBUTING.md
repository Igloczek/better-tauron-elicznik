# Contributing

Thank you for your contribution! To submit changes, fork this repository and open a pull request
against `master`. Every bug fix starts with a failing test (red first) that reproduces the problem
with synthetic or scrubbed data.

## Development setup

Create a virtual environment with Python 3.14 (matching `.python-version`) and install the test
requirements:

```sh
uv python install 3.14
uv venv -p 3.14 --managed-python .venv
uv pip install -p .venv -r requirements_test.txt
```

[uv](https://docs.astral.sh/uv/) and [Bun](https://bun.sh/) are used by the checks; Docker is
needed for the `--ci` hassfest and HACS legs. Keep `requirements_test.txt` in step with
`custom_components/better_tauron_elicznik/manifest.json`, and keep the minimum Home Assistant pin
(`requirements_test_min.txt`, currently 2026.9.0) in step with `hacs.json` and the README.

## Local checks

Run this before every push (it needs uv, Bun and Docker):

```sh
scripts/verify --changed   # ruff, mypy, bun script tests, oss checks and tests related to the changes
scripts/verify --ci        # everything CI checks: both Home Assistant legs, hassfest and HACS
scripts/guard <base>       # before an alpha (origin/master) or stable release (last stable tag)
```

`scripts/verify --full` runs the whole check suite locally, including Ruff's `S` (bandit) security
rules and `tests/test_security.py`. It does not call the network except through the checks listed
above; `--ci` also verifies that the `pytest-homeassistant` pin is the
newest monthly Home Assistant plugin on PyPI. The test suite runs on the latest supported Home
Assistant (its own `pytest-homeassistant`, pinned in `requirements_test.txt`) and on the minimum
Home Assistant 2026.9.0 (`pytest-homeassistant-custom-component`, pinned in
`requirements_test_min.txt`), both on Python 3.14. Only `verify: --ci passed` is green;
`INCOMPLETE` (a skipped leg or an unreadable freshness check) is not. When `--ci` flags the pin,
merge the bump first (Dependabot opens it daily, or update it with any fixes the new Home
Assistant needs), then rebase your work on it.

`scripts/guard` runs the real-path tests and checks that every changed executable line in
`custom_components/better_tauron_elicznik/` is covered; it exits 2 (fail closed) when it cannot
run. The scripts themselves are Bun + TypeScript with no third-party runtime dependencies and
are covered by `bun test tests/scripts` (run by `scripts/verify`). Never rewrite the vendored
`.agent/oss/` playbook by hand; it is synced byte for byte.

## How the integration is built

New integrations changes follow the modern Home Assistant style: typed config entries with
runtime data, `DataUpdateCoordinator`, `RestoreEntity` with last-known-good values, typed
exceptions mapped to `ConfigEntryAuthFailed` or `UpdateFailed`, Repairs issues, redacted
diagnostics, translations in `strings.json` and `translations/{en,pl}.json`, and only public Home
Assistant APIs (`tests/test_private_homeassistant_api.py` enforces the allowlist).

Never add a scheduled/cron GitHub Actions workflow. CI workflows run on push/pull request (the
test matrix, hassfest, HACS) and on published releases; Dependabot updates only the
`pytest-homeassistant` pin.

## Privacy in fixtures and tests

Never commit real TAURON eLicznik credentials, passwords, usernames or email addresses, session
cookies (`PHPSESSID`, `ASP.NET_SessionId`), CSRF/verification tokens, session stores, meter IDs
or meter names, real consumption/generation histories, IP/MAC addresses or personal paths.
Scrub captured responses first and store only synthetic or scrubbed fixtures under
`tests/fixtures/`. Logs and diagnostics must never contain those values; tests inject fake
sentinels and assert they are absent. Adversarial/security tests run only against our own code,
local mocks and fixtures (never live TAURON servers); see [SECURITY.md](SECURITY.md).

## Reporting bugs with an AI agent

For bug reports, see the [`report-problem` skill](.agents/skills/report-problem/SKILL.md) and
[`docs/report-a-problem.md`](docs/report-a-problem.md) so diagnostics and logs arrive redacted
and ready to turn into a regression test. There is no separate report CLI in this repository:
the skill describes the read-only collection and redaction steps, and the agent shows you the
report before posting anything. See [`docs/architecture.md`](docs/architecture.md) for the
project map, [`AGENTS.md`](AGENTS.md) for the compatibility rules and checks, and
[`RELEASING.md`](RELEASING.md) for releases.
