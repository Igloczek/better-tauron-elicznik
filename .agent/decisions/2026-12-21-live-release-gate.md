# Decision: live Home Assistant release gate and hold on 503

Date: 2026-12-21

Stable fork releases require a live Home Assistant end-to-end check, not only unit tests:

- Deploy side by side into `custom_components/better_tauron_elicznik/` (never delete/edit/break
  the existing `tauron_amiplus` entry/files, never leave backup files on HA, never read/copy or
  print credentials, cookies, tokens, meter IDs, real consumption or PII). Compare entity IDs
  on HA only and report counts/status; verify diagnostics redaction, outage handling, services
  and import/rollback.
- **Hold the public tag/release while eLicznik returns HTTP 503/maintenance.** If the service is
  unavailable, test what can be tested and report ready-for-live-test; release only after the API
  recovers, the live end-to-end check passes and the verification gate is satisfied.
- The initial release is `v0.1.0`. Fork tags are `vX.Y.Z` only; upstream tags never return and
  `git push --tags` is forbidden. Push the tag by name and create the release with
  `gh release create ... --verify-tag`.
- The PR to `hacs/default` is held for the maintainer to decide and merge; the release workflow
  deletes shipped pre-releases after a stable release using
  `bun scripts/delete_shipped_prereleases.ts`.
