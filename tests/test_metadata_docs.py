"""Metadata, docs, translations, workflows and OSS onboarding checks."""
from __future__ import annotations

import json
import re
from pathlib import Path

from custom_components.better_tauron_elicznik import issues
from custom_components.better_tauron_elicznik.const import (
    CONF_METER_ID,
    CONF_TARIFF,
    DOMAIN,
    SAFE_DIAGNOSTIC_OPTION_KEYS,
)

ROOT = Path(__file__).parents[1]
COMPONENT = ROOT / "custom_components" / DOMAIN
MANIFEST = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
TRANSLATIONS_EN = json.loads((COMPONENT / "translations" / "en.json").read_text(encoding="utf-8"))
TRANSLATIONS_PL = json.loads((COMPONENT / "translations" / "pl.json").read_text(encoding="utf-8"))


def _flatten(value, prefix=""):
    if isinstance(value, dict):
        flat = {}
        for key, sub in value.items():
            flat.update(_flatten(sub, f"{prefix}.{key}" if prefix else key))
        return flat
    return {prefix: value}


def test_manifest_and_hacs_metadata() -> None:
    assert MANIFEST["domain"] == DOMAIN
    assert MANIFEST["name"] == "Better Tauron eLicznik"
    assert MANIFEST["codeowners"] == ["@Igloczek"]
    assert MANIFEST["config_flow"] is True
    assert MANIFEST["requirements"] == []
    assert "requests" not in (ROOT / "requirements_test.txt").read_text(encoding="utf-8")
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert hacs["filename"] == "better_tauron_elicznik.zip"
    assert hacs["zip_release"] is True
    assert hacs["homeassistant"] == "2026.9.0"
    assert (COMPONENT / "brand" / "icon.png").is_file()
    assert (COMPONENT / "brand" / "icon@2x.png").is_file()
    assert not any("via_device" in path.read_text(encoding="utf-8") for path in COMPONENT.rglob("*.py"))


def test_minimum_home_assistant_agree() -> None:
    minimum = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))["homeassistant"]
    pin = re.compile(
        r"^pytest-homeassistant-custom-component==\S+\s+#\s*homeassistant==(\S+)$", re.MULTILINE
    )
    assert pin.findall((ROOT / "requirements_test_min.txt").read_text(encoding="utf-8")) == [minimum]
    major_minor = ".".join(minimum.split(".")[:2])
    assert f"Home Assistant {major_minor} or newer" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_manifest_version_matches_changelog() -> None:
    releases = re.findall(r"^## (\d+\.\d+\.\d+) - ", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE)
    assert releases and MANIFEST["version"] == releases[0]
    assert MANIFEST["version"] == "0.1.0"


def test_agents_md_size_and_required_sections() -> None:
    raw = (ROOT / "AGENTS.md").read_bytes()
    assert len(raw) <= 6144
    text = raw.decode("utf-8")
    assert ".agent/oss/README.md" in text
    assert "scripts/verify --ci" in text
    assert "scripts/guard" in text
    assert "docker system df" in text
    assert "better_tauron_elicznik" in text


def test_translation_parity_and_structure() -> None:
    strings = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
    assert strings == TRANSLATIONS_EN
    flat_en = _flatten(TRANSLATIONS_EN)
    flat_pl = _flatten(TRANSLATIONS_PL)
    assert set(flat_en) == set(flat_pl)
    for key in (
        "config.step.user.menu_options.import_original",
        "config.step.user.menu_options.import_yaml",
        "config.step.user.menu_options.manual",
        "config.step.import_original_confirm.description",
        "config.step.import_original_confirm.title",
        "config.step.config_options.data.energy_meter_name",
        "config.step.reauth_confirm.data.password",
        "options.step.init.data.store_statistics",
        "services.download_statistics.fields.start_date.name",
        "services.download_statistics.fields.start_date.description",
        "services.clear_cache.fields.device_id.name",
    ):
        assert key in flat_en and key in flat_pl
    for issue_key in issues.ALL_ISSUES:
        assert issue_key in TRANSLATIONS_EN["issues"]
        assert issue_key in TRANSLATIONS_PL["issues"]
    for text in (flat_en, flat_pl):
        for key, value in text.items():
            assert isinstance(value, str) and value.strip(), key
    assert "{name}" in TRANSLATIONS_EN["issues"]["api_unavailable"]["title"]
    assert "{name}" in TRANSLATIONS_EN["issues"]["yaml_block"]["title"]
    yaml_issue = TRANSLATIONS_EN["issues"]["yaml_block"]["description"]
    for placeholder in ("{file}", "{line}", "{snippet}"):
        assert placeholder in yaml_issue


def test_services_yaml_matches_strings() -> None:
    services_yaml = (COMPONENT / "services.yaml").read_text(encoding="utf-8")
    for service in ("download_statistics", "clear_cache"):
        assert f"{service}:" in services_yaml
        assert service in TRANSLATIONS_EN["services"]
    assert "integration: better_tauron_elicznik" in services_yaml
    assert "start_date" in services_yaml


def test_readme_required_content() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for phrase in (
        "Why it's better",
        "Coming from Tauron AMIplus",
        "better_tauron_elicznik.download_statistics",
        "better_tauron_elicznik.clear_cache",
        "docs/report-a-problem.md",
        "Home Assistant 2026.9 or newer",
    ):
        assert phrase in readme, phrase


def test_oss_config_and_playbook_contract() -> None:
    config = json.loads((ROOT / ".agent" / "oss.json").read_text(encoding="utf-8"))
    assert config["repo"] == "Igloczek/better-tauron-elicznik"
    assert config["channel"] == "ha"
    assert config["package"] == "better_tauron_elicznik"
    assert config["verify"] == "scripts/verify --ci"
    assert config["guard"] == "scripts/guard"
    assert config["docs"]["triage"] == ".github/triage.md"
    assert config["docs"]["upstream"] == "TRIAGE.md"
    models = config["models"]
    assert models["primary"] == {
        "instanceId": "opencode",
        "model": "opencode-go/deepseek-v4.1-flash",
        "options": [{"id": "variant", "value": "max"}],
    }
    assert models["council"]["model"] == "opencode-go/muse-ember-1.1"
    assert models["verify"] == {
        "instanceId": "claudeAgent",
        "model": "claude-opus-5-6",
        "options": [{"id": "effort", "value": "medium"}],
    }
    assert (ROOT / "docs" / "FAQ.md").is_file()
    faq = (ROOT / "docs" / "FAQ.md").read_text(encoding="utf-8")
    assert "Generated by .agent/oss/bin/oss_faq.ts" in faq
    assert 'id="eliczniak-maintenance"' in faq


def test_workflows_have_no_cron_and_scripts_are_executable() -> None:
    workflows = list((ROOT / ".github" / "workflows").glob("*.y*ml"))
    assert {path.name for path in workflows} == {
        "tests.yml",
        "hacs.yaml",
        "hassfest.yaml",
        "release.yaml",
    }
    for path in workflows:
        text = path.read_text(encoding="utf-8")
        assert "schedule:" not in text and "cron:" not in text, path.name
    tests = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    assert "homeassistant: [latest, minimum]" in tests
    release = (ROOT / ".github" / "workflows" / "release.yaml").read_text(encoding="utf-8")
    assert "release:" in release and "published" in release
    for script in ("verify", "guard", "delete_shipped_prereleases.ts"):
        path = ROOT / "scripts" / script
        assert path.is_file()
        assert path.stat().st_mode & 0o111
        assert path.read_text(encoding="utf-8").startswith("#!/usr/bin/env bun")


def test_docs_exist_and_no_secret_examples() -> None:
    for relative in (
        "SECURITY.md",
        "FORK.md",
        "ROADMAP.md",
        "CONTRIBUTING.md",
        "RELEASING.md",
        "TRIAGE.md",
        "CHANGELOG.md",
        "docs/architecture.md",
        "docs/report-a-problem.md",
        ".agents/skills/report-problem/SKILL.md",
        ".github/triage.md",
    ):
        assert (ROOT / relative).is_file(), relative
    triage = (ROOT / "TRIAGE.md").read_text(encoding="utf-8")
    for number in (178, 183, 206, 209, 213, 261, 273, 274, 278, 280, 281, 283, 286, 287, 290, 291, 292, 296, 298, 299, 300, 302, 303, 307, 308, 310, 282, 293, 294, 295, 301, 304, 305, 306):
        assert f"/{number})" in triage or f"#{number}" in triage, number
    assert (ROOT / "SECURITY.md").is_file()
    security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    for phrase in ("private vulnerability reporting", "Never probe, fuzz", "local mocks"):
        assert phrase in security
    assert (ROOT / "tests" / "test_security.py").is_file()
    for doc in ("AGENTS.md", "CONTRIBUTING.md", ".agents/skills/report-problem/SKILL.md"):
        text = (ROOT / doc).read_text(encoding="utf-8")
        assert "test_private_homeassistant_api" not in text
        assert "tests/fixtures" not in text
    assert SAFE_DIAGNOSTIC_OPTION_KEYS
    assert CONF_METER_ID and CONF_TARIFF


def test_workflows_are_hardened() -> None:
    workflows = ROOT / ".github" / "workflows"
    expected_uses = {
        "tests.yml": ("actions/checkout@", "actions/setup-python@", "oven-sh/setup-bun@"),
        "hacs.yaml": ("actions/checkout@", "hacs/action@"),
        "hassfest.yaml": ("actions/checkout@", "home-assistant/actions/hassfest@"),
        "release.yaml": (
            "actions/checkout@",
            "actions/setup-python@",
            "oven-sh/setup-bun@",
            "softprops/action-gh-release@",
        ),
    }
    sha = re.compile(r"@[0-9a-f]{40}(?:\s|$)")
    for name, prefixes in expected_uses.items():
        text = (workflows / name).read_text(encoding="utf-8")
        assert "permissions:" in text and ("contents: read" in text or "contents: write" in text)
        for prefix in prefixes:
            lines = [line for line in text.splitlines() if f"uses: {prefix}" in line]
            assert lines, (name, prefix)
            assert all(sha.search(line.split("#", 1)[0]) for line in lines), (name, prefix, lines)
        for line in text.splitlines():
            if "${{" in line and "github.event." in line:
                assert not line.lstrip().startswith(("run:", "version=")), name
        assert "bun-version: latest" not in text, name
    release = (workflows / "release.yaml").read_text(encoding="utf-8")
    assert "bun-version: 1.5.0" in (workflows / "tests.yml").read_text(encoding="utf-8")
    assert "bun-version: 1.5.0" in release
    assert "RELEASE_TAG" in release and "grep -Eq '^v[0-9]+" in release
    assert "persist-credentials: false" in release
    hacs = (ROOT / "scripts" / "lib" / "hacs_leg.ts").read_text(encoding="utf-8")
    verify = (ROOT / "scripts" / "lib" / "verify.ts").read_text(encoding="utf-8")
    assert "sha256:" in hacs and "sha256:" in verify
    assert '--extend-select", "S"' in verify
