# Decision: drop-in compatibility and migration

Date: 2026-12-21

The fork keeps Tauron AMIplus users' setups, entity IDs, dashboards and long-term statistics:

- Own domain `better_tauron_elicznik` installs side by side with `tauron_amiplus`; upstream is
  read-only. Config entry keys, option keys/defaults, unique IDs
  (`tauron-<meter_id>-<sensor_type>`), attributes, statistics IDs/metadata (`tauron_importer`,
  name prefix `Tauron AMIplus`) and the upstream generation-reading `state_class: total` quirk
  are preserved.
- Import copies data/options/session from the original entry, disables it only after user
  confirmation and moves device/entities preserving IDs. Original files/data/options are never
  deleted or edited. Deleting the imported entry restores ownership and re-enables the original.
- Statistics have a single-writer guard (`statistics_conflict`, `original_conflict`): skip writes
  while an enabled original, active legacy YAML block or second fork entry covers the meter.
- Legacy YAML is imported through `config_per_platform`; a `yaml_block` Repair shows the
  redacted block/file/line; takeover waits until the old YAML platform is unloaded and skips a
  colliding unique ID (new entry wins).
- Services exist only in the new domain (`download_statistics`, `clear_cache`); no old-domain
  aliases that would shadow the original's services.
- Any change to this surface is a public-API change documented in FORK.md, needs a council, and
  preserves or explicitly migrates existing entries/tests.
