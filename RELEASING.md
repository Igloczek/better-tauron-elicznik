# Releasing

When a release ships, how it is numbered and what follows it is in the shared playbook
([releases](.agent/oss/topics/releases.md), [alphas](.agent/oss/topics/alphas.md), the
[`ha` channel](.agent/oss/channels/ha.md), [pruning](.agent/oss/topics/pruning.md)). These are the
steps specific to Better Tauron eLicznik.

The first release is **v0.1.0**. Fork tags start at `v0.1.0`; upstream tags were not imported and
never come back. Upstream is read-only: never push, tag, comment, react or run workflows there.
The fork PR to `hacs/default` is prepared only when the maintainer decides and is always held
for the maintainer to merge.

## Stable release `vX.Y.Z`

1. Take everything merged since the last stable tag (`gh release list -R
   Igloczek/better-tauron-elicznik --limit 1`, then `git log <tag>..origin/master`).
2. Security: Ruff's Bandit rules and `tests/test_security.py` pass (part of `scripts/verify`),
   the manifest dependencies have no open advisories (the integration currently has no runtime
   requirements), Actions are SHA-pinned with minimal permissions, and no secret can reach logs,
   diagnostics, attributes or cache files. The Deep Security Review checklist is in
   [SECURITY.md](SECURITY.md) and the shared playbook.
3. The release commit adds the `CHANGELOG.md` section (`## X.Y.Z - YYYY-MM-DD`, `### Added` /
   `### Changed` / `### Fixed` in user language, crediting reporters, contributors and upstream
   PR authors, without GitHub closing keywords) and sets `manifest.json` `version` to `X.Y.Z`
   (the metadata test fails otherwise).
4. On that exact commit, with a clean tree, run `scripts/verify --ci` (must end with
   `verify: --ci passed`, both Home Assistant legs plus hassfest and HACS) and
   `scripts/guard <last stable tag>`. When `--ci` fails because a newer monthly Home Assistant is
   out, merge the `pytest-homeassistant` bump first and release on top of it.
5. **Live Home Assistant release gate.** Deploy the release candidate to a real Home Assistant
   side by side with the original `tauron_amiplus`: install only into
   `custom_components/better_tauron_elicznik/` (never delete, edit or take over the original's
   files or data), run `ha core check`, restart, and verify end to end:
   - eLicznik outage handling (HTTP 503/maintenance page keeps last good values, no forced
     re-login, clear diagnostics/Repairs), without reading or printing credentials;
   - fresh setup, options, services, diagnostics redaction, entity states and statistics
     metadata/continuity (read-only counts/status, no secrets or real meter IDs in reports);
   - a real login/session dashboard containing any change-password/password form is not
     misclassified as a login page (no false `invalid_auth`/reauth), and a maintenance/503 or
     login-page response is still classified correctly;
   - import from the original entry and rollback by deleting the imported entry, comparing
     entity IDs on Home Assistant only and keeping old files untouched;
   - no backup files or temporary artifacts left on Home Assistant.
   **Hold the public release while eLicznik returns 503 maintenance or the live check fails.**
   If the API has recovered and the live end-to-end check and verification gate pass, continue;
   otherwise report ready-for-live-test and do not tag or publish.
6. Check the tag is free (`git ls-remote --tags origin vX.Y.Z`), push it by name
   (`git push origin vX.Y.Z`) and publish:
   `gh release create vX.Y.Z -R Igloczek/better-tauron-elicznik --verify-tag --title vX.Y.Z --notes-file <notes>`.
   Never run `git push --tags`.
7. `.github/workflows/release.yaml` tests the tagged commit, sets the manifest `version`,
   attaches `better_tauron_elicznik.zip` (what `hacs.json` `zip_release`/`filename` installs) and
   deletes the pre-releases the release shipped (`bun scripts/delete_shipped_prereleases.ts`).
   Check the run, the attached zip, that the release is **Latest**, and that `master` CI is green
   afterwards.
8. Pre-releases the workflow did not delete are pruned by hand:
   `bun scripts/delete_shipped_prereleases.ts vX.Y.Z --dry-run` and `gh release list -R
   Igloczek/better-tauron-elicznik`.
9. Update [TRIAGE.md](TRIAGE.md) rows fixed by the release and the release history in
   [ROADMAP.md](ROADMAP.md). Upstream writes nothing; upstream authors are credited in
   CHANGELOG.md and release notes only.

## Alpha `vX.Y.Z-alpha.<issue>.<n>`

On the unmerged pull request head, with a clean tree, `scripts/verify --ci` and
`scripts/guard origin/master` must pass (if a newer monthly Home Assistant is out, merge the
`pytest-homeassistant` bump and rebase the pull request first). Check the tag is free, push it by
name, then:

```sh
gh release create <tag> -R Igloczek/better-tauron-elicznik --prerelease --latest=false --verify-tag
```

The release workflow attaches the zip with the alpha's `manifest.json` version: download it and
check it carries the change. Alpha releases are test builds only; the stable release gate above
still decides when a fix ships. Do not publish an alpha for an issue that is not on the fork
tracker or whose root cause is still unknown.

## Tags

The fork carries only its own `vX.Y.Z` tags, starting at `v0.1.0`; inherited upstream tags were
deleted and never return. Every checkout sets `git config remote.upstream.tagOpt --no-tags` and
`git config remote.origin.tagOpt --no-tags`; never `git push --tags`. Upstream versions are named
by commit or release name (v2.7.3 is `eff7c51`).
