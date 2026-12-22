# Upstream triage

Every open issue and pull request on upstream
[PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus)
on **2026-12-21**: 26 open issues and 9 open pull requests, plus 5 closed bugfix pull requests
reviewed as reference. Each item was read from the audit snapshot (description, comments,
reactions, diffs) and classified against this fork's 0.1.0 code and the release gate in
[RELEASING.md](RELEASING.md). Upstream is **read-only**: nothing is ever posted, pushed,
commented or reacted there; upstream authors receive credit in [CHANGELOG.md](CHANGELOG.md).
Upstream numbers are links to the upstream tracker. Planned work is ranked in
[ROADMAP.md](ROADMAP.md).

**Statuses.**

- **fixed in fork** — the bug or requested root-cause fix is implemented here with tests (or, for
  #310, the handling is implemented and the live check is part of the release gate); it is not
  a claim that upstream shipped it.
- **mitigated** — the user-visible problem is addressed by the fork's design without adding the
  upstream feature request to the public API.
- **deferred** — evaluated and wanted, but scheduled for 1.1.0 because it adds new public
  options, entities or statistics; shape recorded in [ROADMAP.md](ROADMAP.md#feature-requests-kept).
- **needs live data** — needs a live eLicznik reading or reporter diagnostics before a safe fix
  or confirmation; the 2026-12-21 eLicznik maintenance (HTTP 503) blocks live confirmation.
- **planned** / **not planned** — no open item currently falls into these.

**Users** is the number of comments plus reactions recorded for the item in the audit snapshot
(2026-12-21). Closed reference PRs were not included in that detail snapshot,
so their count is shown as `—`.

## Summary

| Status | Open issues | Open PRs | Closed PRs (reference) | Total |
| --- | ---: | ---: | ---: | ---: |
| fixed in fork | 17 | 5 | 5 | 27 |
| mitigated | 2 | 1 | 0 | 3 |
| deferred | 3 | 3 | 0 | 6 |
| needs live data | 4 | 0 | 0 | 4 |
| planned | 0 | 0 | 0 | 0 |
| not planned | 0 | 0 | 0 | 0 |
| **Total** | **26** | **9** | **5** | **40** |

## All items

| Upstream | Type | Subject | Status | Where / why | Reporter / author | Users |
| ---: | --- | --- | --- | --- | --- | ---: |
| [#310](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/310) | issue | Data requests return HTML instead of JSON; all sensors unknown | fixed in fork | HTML/503/502/504/maintenance, consent/login pages and invalid JSON are classified as typed failures, never login errors; cookies and last-known-good values stay (`stale`); Repairs and diagnostics name endpoint status/signature. Live release gate held while eLicznik returns 503. | @marcelkantor | 0 |
| [#308](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/308) | issue | Error adding entity `None` for sensor on HA 2026.12 (`via_device`) | fixed in fork | Deprecated `via_device` removed; entities add without `MissingIntegrationFrame` crash. | @eximius313 | 4 |
| [#307](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/307) | issue | Re-downloads all days after restart (yearly hourly balance) | fixed in fork | Meter-bound persistent daily cache (`Store`), corrupt-tolerant, pruned to configured options; restarts only fetch missing days. | @pupvesper | 0 |
| [#303](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/303) | issue | G12W statistics: separate T1 peak and T2 off-peak entities | deferred | Deferred to 1.1.0 (upstream PR #303 shape) because it adds entities; T1/T2 values remain available in balanced attributes and `tauron_importer` zone statistics. | @skosko1977 | 0 |
| [#302](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/302) | issue | Missing current consumption reading entity | fixed in fork | All upstream sensor types are created (consumption reading included); no `via_device` crash, and last values survive outages instead of disappearing. Live check pending. | @darth-aragoth | 3 |
| [#300](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/300) | issue | Integration keeps showing old tariff after tariff change | fixed in fork | Tariff is read during setup and compared on each successful update; sensor `tariff` attributes and device registry `sw_version` update once on change. | @lakusz1github | 0 |
| [#299](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/299) | issue | `KeyError: 0` in `statistics.get_stats` when consumption and generation have different hour counts | fixed in fork | Balanced series pair hours by `(Date, Hour)`, skip unpaired hours and empty datasets; each statistic writes in isolation. | @krzysztof-siudzinski | 0 |
| [#298](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/298) | issue | Current power entity not available (G13, `via_device`) | fixed in fork | Same root cause as #308; entities add reliably; tariff/zone NameError fixed. | @lkostrowski | 1 |
| [#296](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/296) | issue | Reauth after password change fails with "Creates a new entry in a 'reauth' flow" | fixed in fork | Reauth uses `async_update_reload_and_abort` on the existing entry, preserving options and credentials update. | @Straq | 0 |
| [#292](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/292) | issue | Sensors unavailable in Home Assistant (HA 2025.8.3, G11) | needs live data | Below supported Home Assistant 2026.9.0 and no logs/diagnostics; ask for one-click diagnostics and reproduce on 2026.9+ first. | @Kudlacis | 0 |
| [#291](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/291) | issue | Error adding entity `None` (`via_device`) | fixed in fork | Deprecated `via_device` removed. | @ArmenVanlasso | 1 |
| [#290](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/290) | issue | Unexpected error updating listener (`KeyError: '2'` in `get_balanced_data`) | fixed in fork | Zone names use per-response names with safe fallback; unknown zone never raises `KeyError`. | @ArmenVanlasso | 0 |
| [#287](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/287) | issue | G12W 12-month zone split mismatch (T1/T2) | needs live data | Fork aggregates matched hours and keeps response zone names; comparing the 12-month split needs live eLicznik data once maintenance ends (and sensor/statistic checks on 2026.9+). | @dareksin78 | 1 |
| [#286](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/286) | issue | Error adding entity `None` on HA 2026.9.0 (`via_device`) | fixed in fork | Deprecated `via_device` removed. | @frontier74 | 10 |
| [#283](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/283) | issue | Delayed Home Assistant startup | fixed in fork | Non-blocking setup: services once, sensor platform forwarded with `update_before_add=False`, first refresh in a background task; persistent daily cache. | @tj57 | 0 |
| [#281](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/281) | issue | Cannot install via config flow (HA 2026.7.4) | needs live data | No logs/diagnostics and below supported HA 2026.9.0; ask for diagnostics and reproduce on 2026.9+. | @lukaszoramus | 2 |
| [#280](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/280) | issue | `ValueError: Config entry eLicznik [...] already been setup!` | fixed in fork | Unique ID is the meter ID; config, discovery and import deduplicate; setup is single-path and non-blocking. | @travnick | 0 |
| [#278](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/278) | issue | Prevent login lockout after repeated HA restarts | fixed in fork | Session validated first; persisted protective throttle (3 login POSTs/10 min → 30 min pause) and rate-limit exponential backoff; interactive config/reauth exempt. No fixed startup delay. | @3jam3 | 1 |
| [#274](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/274) | issue | G13 zone names T1 vs T3 | needs live data | Zone labels come from eLicznik's response names with fallback; live G13 comparison needed after 503 maintenance before confirming the label mapping. | @01lk | 5 |
| [#273](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/273) | issue | `KeyError` on unknown tariff zone in `get_balanced_data()` | fixed in fork | Safe zone-name fallback (`zone_names.get(zone, ...)`), also covers missing names on single-day responses; ported from PR #293. | @adalbert681 | 3 |
| [#261](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/261) | issue | Missing T1 data, G12W (all energy in T2) | fixed in fork | Zone/tariff mapping robustness and balanced/statistics pairing fixes; missing zone names no longer drop or crash data. | @andrzejkla | 21 |
| [#213](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/213) | issue | Energy dashboard cost calculation shows 0.00 | deferred | Deferred to 1.1.0 (upstream PR #282 shape) because it adds options/statistics; Home Assistant does not derive cost from imported statistics. | @radekoo92 | 9 |
| [#209](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/209) | issue | Fixed update time instead of interval | mitigated | Restart/login lockout addressed by session-first validation, persistent throttle and backoff; a fixed clock-time option is not added in 0.1.0 (no new options). | @piotr-grosicki | 20 |
| [#206](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/206) | issue | Multiply `sum_generation` by 0.8 (prosument ratio) | deferred | Deferred to 1.1.0 (upstream PR #295 shape); ratio can be applied in templates from attributes/statistics now. | @Piotrszofer | 5 |
| [#183](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/183) | issue | Platform does not generate unique IDs; slow startup/login failures | fixed in fork | Meter-ID unique ID deduplicates entries and discovery; non-blocking setup and session restore/throttle remove startup/login churn. | @3jam3 | 6 |
| [#178](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/issues/178) | issue | Proposal: data after hourly balancing | mitigated | Balanced per-zone values are already exposed in existing balanced attributes and `tauron_importer` hourly statistics; fixes keep them correct and documented. No new entities/attributes in 0.1.0. | @xtronets | 21 |
| [#282](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/282) | PR | Add optional energy cost statistics | deferred | New option + statistics; deferred to 1.1.0 ([ROADMAP](ROADMAP.md#feature-requests-kept)). | @addun | 7 |
| [#293](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/293) | PR | Fix `KeyError` in `get_balanced_data()` and drop deprecated `via_device` | fixed in fork | Both changes reimplemented/tested: safe zone fallback and `via_device` removal. | @morbiasz | 4 |
| [#294](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/294) | PR | Add reactive power and net-billing sensors | deferred | New sensors/statistics and unverified extra eLicznik API `type` values; deferred to 1.1.0. | @morbiasz | 0 |
| [#295](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/295) | PR | Configurable prosument ratio for virtual energy bank | deferred | New option/entity; deferred to 1.1.0 ([ROADMAP](ROADMAP.md#feature-requests-kept)). | @morbiasz | 0 |
| [#301](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/301) | PR | Non-blocking first download; persistent daily cache; configurable-range cutoff | fixed in fork | All three reimplemented with tests: background first refresh, meter-bound persistent cache, option-aware cache cut-off. | @przymul | 0 |
| [#304](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/304) | PR | Fix lost hour in statistics on autumn DST change | fixed in fork | Repeated local hour mapped to `fold=1`; ported with DST tests. | @afnbabfA | 0 |
| [#305](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/305) | PR | Fix 29 February crash; stop logging session cookie values | fixed in fork | `one_year_before()` handles 29 Feb; logs never include cookie values, credentials or response bodies. | @afnbabfA | 0 |
| [#306](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/306) | PR | Use the last complete day in daily sensors | fixed in fork | Daily sensors use the last complete day (up to 7 days; same day for consumption/generation when balanced) and fall back to yesterday. | @afnbabfA | 0 |
| [#311](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/311) | PR | Don't block HA startup, cache eLicznik data across restarts | mitigated | Overlaps #299, #301, #305, #307 and #310: non-blocking setup, persistent cache/cut-off, HTTP timeouts, statistics pairing/error isolation, single options reload, no cookie/HTML logs, one reused session, balanced sensor pairing, `requests` removal and HTTP >= 500 abort are implemented and tested with fake eLicznik responses; failed-update retry backoff is not implemented (only login/rate-limit backoff); sensors keep last-known-good values as `stale` instead of `unavailable` by design. | @manwe-pl | 0 |
| [#289](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/289) | closed PR | Remove deprecated `via_device` parameter from `device_info` | fixed in fork | Same fix implemented in this fork; upstream PR closed unmerged. | @skoczo | — |
| [#265](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/265) | closed PR | G13 tariff not showing all zones | fixed in fork | Superseded by safe zone/name mapping and balanced fixes; upstream PR closed unmerged. | @bzyx | — |
| [#257](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/257) | closed PR | Handle null `EC` values in balanced data | fixed in fork | Null/missing `EC` filtered in balanced data and statistics. | @grest | — |
| [#256](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/256) | closed PR | Fix sensor crashes on missing readings and preserve zone names | fixed in fork | Missing readings and unknown zones no longer crash sensors; response zone names preserved with fallback. | @szkocot | — |
| [#250](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus/pull/250) | closed PR | Fix `TypeError: float()` on `None` EC value in statistics and sensor | fixed in fork | Null/missing `EC` values filtered in statistics and sensors. | @tusek | — |

## Notes

- **#310** is the root cause of the current live outage (eLicznik returns maintenance HTML/503).
  The fork's handling is implemented and tested with fake responses; confirmation on the live
  API and the public 0.1.0 release are held until eLicznik recovers.
- **#274, #287** need a live G13/G12W response; **#281, #292** need reporter diagnostics first.
- **#278/#209** fix login lockout without adding the requested fixed-time option; if users still
  ask for a fixed schedule, it can be designed as a 1.1 option with compatibility notes.
- **Deferred** items (#206, #213, #303 and PRs #282, #294, #295) add public options, entities or
  statistics and are listed with intended shapes in [ROADMAP.md](ROADMAP.md#feature-requests-kept).
- Closed upstream bugfix PRs #289, #265, #257, #256 and #250 were closed unmerged; the same
  fixes are implemented and tested here.
