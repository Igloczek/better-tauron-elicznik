# Decision: per-project autopilot model selection

Date: 2026-12-21

This project opted into the oss-autopilot per-consumer model selection for its work and
council, keeping verification as a separate gate:

- `.agent/oss.json` carries an optional `models` object with `primary`, `council` and `verify`
  selections (`{instanceId, model, options: [{id, value}]}`): primary DeepSeek V4.1 Flash
  (variant max), council Muse Ember 1.1 (variant max), verify Claude Opus 5.5 (effort medium).
- Existing/other projects without `models` keep the previous default behaviour; the workflow
  reads the selection data-driven. The verification gate is verification-only and never has
  design/implementation authority.
- If the current vendored schema/checker rejects the new `models` key, vendor the updated
  playbook/schema before installing or validating; the key is valid once the schema extension
  lands.
- This note is public project metadata only; it contains no credentials, tokens or private
  information.

Follow-up, 2026-12-21: on the maintainer's request, verify moved from Claude Opus 5.5 to Claude Opus 5.6; primary, council and effort settings are unchanged.
