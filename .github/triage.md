# Issue triage: project facts

How issues are handled, replied to and closed is in the shared playbook
([triage](../.agent/oss/topics/triage.md), [comms](../.agent/oss/topics/comms.md),
[issue ledger](../.agent/oss/topics/issue-ledger.md)). This file adds only what is specific to
Better Tauron eLicznik.

## Docs

- Users: [README.md](../README.md), [docs/FAQ.md](../docs/FAQ.md) (update, test builds, going
  back, what to attach, and the extra answers for switching from Tauron AMIplus, eLicznik
  maintenance, tariffs, statistics and upstream issues),
  [docs/report-a-problem.md](../docs/report-a-problem.md).
- Behaviour and scope: [FORK.md](../FORK.md), [ROADMAP.md](../ROADMAP.md),
  [CHANGELOG.md](../CHANGELOG.md), [TRIAGE.md](../TRIAGE.md) (every open upstream issue/PR and
  its status), [docs/architecture.md](../docs/architecture.md).
- Releases: `gh release list -R Igloczek/better-tauron-elicznik` (a version a user names may not
  exist).

## Scope

- Supported: Home Assistant 2026.9 or newer, TAURON eLicznik meters (Polish distributor TAURON
  Dystrybucja), tariffs G11/G12/G12W/G13, config flow and legacy YAML migration, Statistics
  (`tauron_importer`), services under `better_tauron_elicznik`.
- Not here: other distributors' portals, local meter hardware, Moj TAURON payments, dynamic
  price/tariff schedules, billing/invoice calculations, the Home Assistant dashboard card. Point
  users to [ROADMAP.md](../ROADMAP.md#not-planned) or the relevant project.
- **Upstream items:** Tauron AMIplus upstream is read-only for this fork. A user asking about an
  upstream issue gets its row in [TRIAGE.md](../TRIAGE.md); never post to the upstream tracker.
- **Import from Tauron AMIplus:** if the original entry is still enabled, only one writer may
  write `tauron_importer` statistics; Repairs (`statistics_conflict`, `original_conflict`) explains
  the fix. Never tell a user to delete the original's files or data; the supported flow disables
  it and deleting the imported entry rolls back.

## What to ask reporters for

- **Bugs:** the one-click **Download diagnostics** file first (**Settings -> Devices & services ->
  Better Tauron eLicznik -> ⋮ -> Download diagnostics**). It holds integration/Home Assistant
  versions, tariff, non-secret options, active Repairs, cache/health counters and endpoint
  signatures with secrets removed.
- If diagnostics are not enough or the setup needs the reporter's meter data, give them the
  `report-problem` prompt from [docs/report-a-problem.md](../docs/report-a-problem.md). The
  skill is [.agents/skills/report-problem/SKILL.md](../.agents/skills/report-problem/SKILL.md);
  it is a manual read-only redaction procedure (there is no report CLI in this repository).
- **Agent-prepared reports** are labelled `agent-report` when complete. Check that they contain
  versions, tariff, options, symptom, diagnostics/health or log excerpt, and no secrets. Ask for
  missing fields by name; do not ask for raw session files or full histories.
- **Tariff/meter issues:** tariff name (G11/G12/G12W/G13), meter type if known, enabled options,
  whether eLicznik itself shows the data correctly, and whether the eLicznik site currently shows
  a maintenance/503 page. Never ask for the full meter ID, credentials, cookies or personal
  data.
- **Migration/import:** original integration version, whether the old entry is still enabled,
  active Repairs keys (`original_left`, `yaml_block`, `statistics_conflict`, `original_conflict`)
  and whether the entity/statistics history still matches after retrying.

## Leaked secrets

Watch for real credentials and private data in issues, diagnostics, logs and comments:
eLicznik passwords, usernames/email addresses, `PHPSESSID`, `ASP.NET_SessionId`, CSRF or
verification tokens, stored session contents, Home Assistant long-lived access tokens, the full
`energy_meter_id` or meter names, real consumption/generation histories, private IP/MAC
addresses and personal names/paths. Remove or edit the secret out immediately (or ask the user
to edit), and tell the user to change their eLicznik password and/or invalidate the session in
the portal (and revoke the Home Assistant token if one leaked), so the leaked session can no
longer be used. Keep the rest of the report intact.

## Reproducing

Use the local checks (`scripts/verify --changed`, `scripts/guard`, or `.venv/bin/pytest
tests/<file>`) with the integration source and synthetic/scrubbed fixtures under `tests/`. The
fake eLicznik in tests simulates JSON answers, maintenance/503 HTML, consent/login HTML and
missing data; never connect a test to a user's or the maintainer's Home Assistant or eLicznik
account. For a live-only question (for example G13 zone names), leave the row `needs live data`
in TRIAGE.md and record what exact redacted output is needed. Never write to upstream.

## Labels

`bug`, `enhancement`, `question`, `documentation`, `agent-report`, `triaged`, `duplicate`,
`invalid`, `wontfix`, `help wanted`, `good first issue`, `awaiting-live-test`.

## Confirmation rules

- Issues stay open until the reporter confirms the fix (or the maintainer closes them); test
  builds/pre-releases stay experimental until confirmation. Never close for silence.
- A report that turns out to be user configuration, an outdated Home Assistant (< 2026.9), a
  current eLicznik maintenance/503 outage, or a feature listed as deferred/not planned in
  ROADMAP.md is answered with the matching FAQ/ROADMAP link instead of a code change.
- For a confirmed upstream bug fixed in this fork, add/keep its row in TRIAGE.md and credit the
  reporter in CHANGELOG.md; upstream receives no comment or reaction.
