# Security Policy

## Supported versions

Only the latest stable release of Better Tauron eLicznik (currently the `0.1.x` line) receives
security fixes. Pre-release and test builds are provided for testing only and should not be used
without an easy rollback.

## Reporting a vulnerability

Report security problems **privately** through GitHub's private vulnerability reporting:

- <https://github.com/Igloczek/better-tauron-elicznik/security/advisories/new>

Do not open a public issue for a vulnerability, and never include real passwords, usernames,
session cookies, tokens, meter IDs, addresses or raw account data in a report, diagnostic file,
screenshot or pull request. Use synthetic examples and the redacted **Download diagnostics**
output; see [docs/report-a-problem.md](docs/report-a-problem.md) for the redaction rules.

Include the affected version, the affected security property, minimal reproduction steps against
our own code/test harness, and the impact. We aim to acknowledge reports within a few days and
will coordinate a fix, release and disclosure through the private advisory.

## Scope and testing rules

In scope: the Home Assistant integration in `custom_components/better_tauron_elicznik/`, its
authentication/session/parsing/migration/statistics code, and its workflows and scripts in this
repository.

Out of scope: TAURON's own servers and accounts. **Never probe, fuzz, scan or send malformed
traffic to live TAURON/eLicznik servers, or use another person's account.** Adversarial tests run
only against our own code, local mocks and fixtures, or the maintainer's own Home Assistant
instance. Good-faith research that follows this rule will not be pursued; do not access data that
is not yours.

## Built-in hardening

- Credentials, session cookies, tokens, meter IDs and meter names are excluded from logs
  (including `DEBUG`), diagnostics, entity attributes and cache files.
- Requests only follow HTTPS URLs on the exact allowlisted TAURON hosts, including form actions
  extracted from HTML and redirects; credential-bearing form bodies are never resent across
  origins or after method-changing redirects.
- Response bodies are size-capped and timed out; HTML is parsed by a linear parser and JSON
  parsing rejects malformed, unexpected or non-finite data with typed errors.
- Config/options/service inputs are bounded (dates, names, meter IDs, ranges) and statistics
  updates enforce a maximum history window.
- CI workflows use minimal permissions, SHA-pinned actions, digest-pinned Docker images and do not
  interpolate untrusted GitHub event fields into shell scripts.
- `tests/test_security.py` holds regression tests for these properties; Ruff's bandit (`S`) rules
  run through `scripts/verify`.
