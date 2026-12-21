# Report a problem

Something wrong with your TAURON eLicznik sensors, login, statistics, Repairs, tariff or
migration from Tauron AMIplus? Let an AI agent help you prepare a complete, redacted report you
review before anything is posted.

You describe the problem in your own words; the agent reads your integration's diagnostics,
active Repairs issues, entity metadata and relevant log lines with your permission, removes all
private data, shows you the final report, and only posts it to the fork's issue tracker after
you confirm. Agent-prepared reports are labelled `agent-report` on the tracker when triaged.

## What you need

- An AI agent that can run commands on your computer, such as **Claude Code**, **Codex**,
  **Cursor**, or a similar coding agent. A chat window that cannot run commands is not enough.
- Access to your Home Assistant: either a temporary long-lived access token or an
  already-logged-in browser tab the agent can read. The agent only reads.
- No extra Python/Bun tooling is required: the report-problem skill contains the read-only
  collection and redaction instructions. There is no bundled report CLI or script in this
  repository yet; the agent follows the checklist and you review the result.

## Three steps

### 1. Give your agent this instruction

Copy it, and replace the last line with your problem:

```text
Read https://raw.githubusercontent.com/Igloczek/better-tauron-elicznik/master/.agents/skills/report-problem/SKILL.md
and follow it to report this problem with my TAURON eLicznik integration:

<describe what is wrong, e.g. "all sensors are stale since the eLicznik maintenance page appeared">
```

Describe what you see, not what you think the cause is. "Setup succeeds, but daily sensors stay
unknown after the 503 page" is perfect. Do not include your password, cookies, meter ID or
consumption values in the prompt.

### 2. Give it access when it asks

The agent will ask for temporary Home Assistant access. The simplest way is a long-lived access
token:

1. In Home Assistant, click your name in the bottom-left corner.
2. Open the **Security** tab.
3. Scroll to **Long-lived access tokens** and choose **Create token**.
4. Name it `tauron elicznik report`, copy the token, and paste it to the agent together with
   the address you use to open Home Assistant (for example `http://homeassistant.local:8123`).

The agent only reads. Delete the token on the same page when you are done.

If your agent can control your browser, it may use your open Home Assistant tab instead and not
ask for a token. You can also export **Download diagnostics** yourself from **Settings → Devices
& services → Better Tauron eLicznik → ⋮ → Download diagnostics** and give the file to the agent;
that file is already redacted by the integration.

### 3. Review and confirm

The agent shows you the rendered, redacted report it wants to post and waits for your **yes**
before creating any issue or comment on GitHub. Review it carefully. If something private is
still there, tell the agent to remove it; it must update the report and show it again. After you
confirm, the agent files the report and gives you the link.

If the agent finds that the problem is a known eLicznik maintenance window, an unsupported Home
Assistant version, a setting, or an already tracked issue/roadmap item, it tells you what to do
instead of filing a new issue.

## What leaves your computer

The report contains only the minimum needed to reproduce and diagnose the problem:

- integration and Home Assistant versions, Python/installation type, tariff (G11, G12, G12W,
  G13) and enabled non-secret options;
- the redacted one-click diagnostics file (versions, tariff, options, health/reason codes and
  counters, cache summary, active Repairs, data availability/date ranges/zone names, endpoint
  status/content-type/signature — no credentials, cookies, meter IDs, response bodies or URLs);
- active Repairs issue keys and redacted descriptions;
- relevant entity states/attributes and log lines for `custom_components.better_tauron_elicznik`
  and `tauron_amiplus`, with secret values and personal names replaced by neutral aliases;
- only when needed for a statistics or tariff bug, a small example value that you explicitly see
  and approve in the final report (never a full consumption/generation history).

It never contains:

- your eLicznik username/email or password;
- session cookies (`PHPSESSID`, `ASP.NET_SessionId`), CSRF/verification tokens, login form data
  or the stored session file;
- your Home Assistant long-lived access token, bearer headers or API keys;
- your full meter ID (`energy_meter_id`), meter name, or personal entity/device names (they are
  replaced with stable aliases like `<meter>` and `sensor.elicznik_...`);
- real consumption or generation histories, private IP/MAC addresses, home file paths, or raw
  HTML/JSON response bodies.

The agent does not change anything in Home Assistant, does not call services, does not read
`.storage`, `secrets.yaml` or credential files, and posts nothing until you review the rendered
report and confirm.

## No agent?

Use the [bug form](https://github.com/Igloczek/better-tauron-elicznik/issues/new?template=bug_report.yml)
and attach the **Download diagnostics** file from Home Assistant (**Settings → Devices & services
→ Better Tauron eLicznik → ⋮ → Download diagnostics**). It already holds versions, tariff,
options, active repairs, cache/health counters and endpoint signatures with secrets removed.
Debug logs are needed only when asked for; before attaching any log, remove passwords, cookies,
tokens, meter IDs, email addresses and consumption values. Hand-written reports without
diagnostics take longer to triage, so triage may ask for the diagnostics file or suggest an
agent-prepared report.

## If the maintainer asks something

You will get a GitHub notification. Point your agent at the issue link and ask it to prepare a
redacted response; it must show you the text and wait for your confirmation before commenting or
editing the issue.

## For agents and maintainers

The procedure is the [report-problem skill](../.agents/skills/report-problem/SKILL.md). Triage
facts and leak handling are in [`.github/triage.md`](../.github/triage.md); the project map is in
[`docs/architecture.md`](architecture.md). A complete report should be reproducible from the
included redacted data or state what is still missing (for example a capture from the reporter's
meter). New issues are triaged by an AI agent following `.github/triage.md`.
