# Dual Home Assistant test legs and Python

- `.python-version` is 3.14 and both CI/test legs run on Python 3.14. The minimum leg installer,
  `pytest-homeassistant-custom-component==0.13.363`, installs and runs Home Assistant 2026.9.0 on
  Python 3.14 (verified on this host).
- `requirements_test.txt` pins `pytest-homeassistant==2026.12.2` for the latest leg (the plugin
  exists only from Home Assistant 2026.11 onward) and is checked monthly by
  `scripts/verify --ci` against PyPI; Dependabot bumps only that package daily. A newer monthly
  Home Assistant release makes `--ci` fail until the pin is bumped.
- `requirements_test_min.txt` holds the community harness/custom-component pin for the minimum
  Home Assistant 2026.9.0 declared in `hacs.json` and the README. The minimum leg composes
  requirements by removing the `pytest-homeassistant==` line from `requirements_test.txt` and
  appending `requirements_test_min.txt` (same as the `tests.yml` workflow).
- `uv python install 3.14` plus `uv venv -p 3.14 --managed-python .venv` builds local test
  environments; `scripts/verify --ci` builds `.venv` and `.venv-ha-min` when missing and uses
  uv for both legs. Docker is needed for hassfest/HACS legs; never run `docker system df` on
  this host (Docker disk-usage accounting caused an OOM incident).
- `scripts/verify --ci` exits 2 (`INCOMPLETE`) when any leg or freshness check is skipped;
  only `verify: --ci passed` is green.
