# Drop-in compatibility surface

Users migrating from Tauron AMIplus must keep their setup, history and dashboards. The public
compatibility surface is locked in FORK.md and AGENTS.md:

- Domain `better_tauron_elicznik` installs side by side with `tauron_amiplus`. Entry data keys
  (`username`, `password`, `energy_meter_id`, `energy_meter_name`, `tariff`) and option keys /
  defaults (`show_generation_sensors`, `show_balanced_sensors`, `show_balanced_year_sensors`,
  `show_12_months_sensors`, `show_configurable_sensors`, `show_configurable_sensors_date`,
  `store_statistics`) keep upstream names.
- Unique IDs stay `tauron-<meter_id>-<sensor_type>` (YAML adoption retargets to the same);
  sensor attributes (`tariff`, `date`/`data_range`, `sum_consumption`, `sum_generation`, zone
  attributes) stay. Preserved quirk: generation reading keeps `state_class: total` while
  consumption reading is `total_increasing`.
- Statistics stay in `tauron_importer`: IDs `tauron_importer:<meter_id>_<suffix>` plus
  `_zone_<zone_id>`, unit kWh, `unit_class: energy`, metadata name prefix `Tauron AMIplus`.
- Import copies data/options/session, confirms disabling the original entry
  (`disabled_by=user`) and moves device/entities preserving IDs; old files/data/options are never
  deleted or edited. Deleting the imported entry restores ownership and re-enables the original.
- Only one writer of `tauron_importer` statistics per meter: the guard pauses writes and raises
  `statistics_conflict`/`original_conflict` while an enabled original, active legacy YAML block
  or second fork entry exists.
- Legacy YAML `platform: tauron_amiplus` is imported via `config_per_platform`; a `yaml_block`
  Repair shows the redacted block/file/line. Takeover waits until the old platform is unloaded;
  a colliding target unique ID keeps the new entry's entity.
- Services live only under `better_tauron_elicznik` (`download_statistics`, `clear_cache`); never
  add old-domain aliases (they would shadow the original's services).
