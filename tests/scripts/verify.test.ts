// Tests for scripts/verify: changed-file mapping, --ci legs/invariants,
// requirements composition, tool resolution and PyPI freshness (mocked fetch).
import { afterEach, describe, expect, test } from "bun:test";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { HACS_CHECK_PY, hacsCommand } from "../../scripts/lib/hacs_leg.ts";
import {
  composeRequirements,
  harnessPins,
  latestPinIsNewest,
  newestStableFromReleases,
  requirementsForLeg,
} from "../../scripts/lib/requirements.ts";
import {
  allCiLegs,
  CI_WORKFLOWS,
  CORE_FILES,
  ensureVenv,
  INCOMPLETE,
  INTEGRATION,
  main,
  parseArgs,
  relatedTests,
  resolveTool,
  runCi,
  selectTests,
  workerArgs,
} from "../../scripts/lib/verify.ts";

const ROOT = join(import.meta.dir, "../..");
const temps: string[] = [];

function makeRoot(files: Record<string, string> = {}): string {
  const root = mkdtempSync(join(tmpdir(), "tauron-verify-test-"));
  temps.push(root);
  for (const [path, content] of Object.entries(files)) {
    const target = join(root, path);
    mkdirSync(join(target, ".."), { recursive: true });
    writeFileSync(target, content);
  }
  return root;
}

afterEach(() => {
  for (const dir of temps.splice(0)) rmSync(dir, { recursive: true, force: true });
});

describe("relatedTests: core and unmapped files need the full suite", () => {
  const core = [
    ...CORE_FILES,
    "scripts/lib/verify.ts",
    "scripts/lib/guard.ts",
    "scripts/lib/prereleases.ts",
    "tests/conftest.py",
    "tests/harness.py",
    "tests/fixtures/example.json",
    INTEGRATION + "__init__.py",
    INTEGRATION + "coordinator.py",
    INTEGRATION + "manifest.json",
    INTEGRATION + "translations/en.json",
    INTEGRATION + "statistics.py",
  ];
  for (const path of core) {
    test(path, () => {
      expect(relatedTests(path, makeRoot())).toBeNull();
    });
  }

  test("an unmapped python script needs the full suite", () => {
    const root = makeRoot({ "tests/test_metadata_docs.py": "nothing relevant\n" });
    expect(relatedTests("scripts/some_new_tool.py", root)).toBeNull();
  });
});

describe("relatedTests: a changed file runs the tests that use it", () => {
  test("a test file maps to itself", () => {
    const root = makeRoot({ "tests/test_config_flow.py": "" });
    expect(relatedTests("tests/test_config_flow.py", root)).toEqual(new Set(["tests/test_config_flow.py"]));
  });

  test("a deleted test file runs no tests", () => {
    expect(relatedTests("tests/test_deleted.py", makeRoot())).toEqual(new Set());
  });

  test("docs and workflows map to python tests mentioning them", () => {
    const root = makeRoot({
      "tests/test_metadata_docs.py": "reads CHANGELOG.md and release.yaml and workflows\n",
    });
    expect(relatedTests("CHANGELOG.md", root)?.has("tests/test_metadata_docs.py")).toBe(true);
    expect(relatedTests(".github/workflows/release.yaml", root)?.has("tests/test_metadata_docs.py")).toBe(true);
    expect(relatedTests("FORK.md", root)).toEqual(new Set());
  });

  test("script tests are covered by bun test, not the python selection", () => {
    expect(relatedTests("tests/scripts/verify.test.ts", makeRoot())).toEqual(new Set());
  });

  test("selectTests falls back to the full suite when the base is unknown", () => {
    const root = makeRoot();
    expect(selectTests(root, "no-such-ref", () => {})).toBeNull();
  });
});

describe("workflow invariant", () => {
  function workflowFiles(): Map<string, string> {
    const dir = join(ROOT, ".github", "workflows");
    const files = new Map<string, string>();
    for (const name of readdirSync(dir).filter((n) => /\.ya?ml$/.test(n)).sort()) {
      files.set(name, readFileSync(join(dir, name), "utf8"));
    }
    return files;
  }

  test("every workflow that checks a push has a local --ci leg", () => {
    const checking = new Set(
      [...workflowFiles()]
        .filter(([, content]) => /^\s{2}(push|pull_request):/m.test(content))
        .map(([name]) => name),
    );
    expect(checking).toEqual(new Set(Object.keys(CI_WORKFLOWS)));
  });

  test("the tests matrix maps to both Home Assistant legs", () => {
    const tests = workflowFiles().get("tests.yml") ?? "";
    const match = /homeassistant:\s*\[([^\]]+)\]/.exec(tests);
    const matrix = (match?.[1] ?? "").split(",").map((s) => s.trim()).filter(Boolean);
    expect(matrix).toEqual(["latest", "minimum"]);
    expect(CI_WORKFLOWS["tests.yml"]).toEqual(matrix.map((name) => `Home Assistant ${name}`));
    expect(allCiLegs()).toContain("Home Assistant latest");
    expect(allCiLegs()).toContain("Home Assistant minimum");
  });

  test("no workflow is scheduled", () => {
    for (const [name, content] of workflowFiles()) {
      expect(content, name).not.toMatch(/\bschedule:/);
      expect(content, name).not.toMatch(/\bcron:/);
    }
  });

  test("dependabot bumps only the latest harness", () => {
    const config = readFileSync(join(ROOT, ".github", "dependabot.yml"), "utf8");
    expect(config.match(/dependency-name:/g)).toHaveLength(1);
    expect(config).toContain("dependency-name: pytest-homeassistant\n");
    expect(config).not.toContain("pytest-homeassistant-custom-component");
  });
});

describe("requirements composition", () => {
  const latest = "pytest-homeassistant==2026.12.2\npytest-cov\nruff==0.17.7\n";
  const minimum = "pytest-homeassistant-custom-component==0.13.363  # homeassistant==2026.9.0\n";

  test("minimum drops the latest pin and appends the minimum pin, like CI", () => {
    const composed = composeRequirements(latest, minimum, "minimum");
    const pins = composed.split("\n").filter((l) => l.startsWith("pytest-homeassistant-custom-component=="));
    expect(pins).toHaveLength(1);
    expect(pins[0]).toBe(minimum.trim());
    expect(composed).not.toContain("pytest-homeassistant==2026.12.2");
    expect(composeRequirements(latest, minimum, "latest")).toBe(latest);
  });

  test("requirementsForLeg reads the repository files", () => {
    const root = makeRoot({ "requirements_test.txt": latest, "requirements_test_min.txt": minimum });
    expect(requirementsForLeg(root, "latest")).toBe(latest);
    expect(requirementsForLeg(root, "minimum")).toBe(composeRequirements(latest, minimum, "minimum"));
    expect(harnessPins(latest)).toEqual(["2026.12.2"]);
  });

  test("a matching venv stamp is reused; missing uv skips the leg", async () => {
    const root = makeRoot({
      ".python-version": "3.14\n",
      "requirements_test.txt": latest,
      "requirements_test_min.txt": minimum,
      ".venv/bin/pytest": "",
    });
    writeFileSync(join(root, ".venv", "verify-requirements.txt"), `# python 3.14\n${latest}`);
    const cached = await ensureVenv("latest", root, { log: () => {} });
    expect(cached).toEqual({ ok: true, venv: join(root, ".venv") });

    const emptyPath = makeRoot();
    const skipped = await ensureVenv("minimum", root, { env: { PATH: emptyPath }, log: () => {} });
    expect(skipped.ok).toBe(false);
    if (!skipped.ok) expect(skipped.skip).toContain("uv is not installed");
  });
});

describe("tool resolution and workers", () => {
  test("VERIFY_VENV wins, then PATH, else the setup command", () => {
    const root = makeRoot({ ".venv/bin/ruff": "", "fakebin/mypy": "" });
    expect(resolveTool("ruff", root, { PATH: "" })).toBe(join(root, ".venv", "bin", "ruff"));
    const bin = join(root, "fakebin");
    expect(resolveTool("mypy", root, { PATH: bin, VERIFY_VENV: join(root, ".venv") })).toBe(join(bin, "mypy"));
    expect(() => resolveTool("nope-tool", root, { PATH: "" })).toThrow("uv python install 3.14");
  });

  test("worker args honour VERIFY_WORKERS and run tiny selections serially", () => {
    const root = makeRoot({ "tests/test_small.py": "x = 1\n", "tests/test_big.py": "x = 1\n".repeat(10_000) });
    expect(workerArgs(null, root, { VERIFY_WORKERS: "0" })).toEqual(["-p", "no:xdist"]);
    expect(workerArgs(null, root, { VERIFY_WORKERS: "3" })).toEqual(["-n", "3"]);
    expect(workerArgs(["tests/test_small.py"], root, {})).toEqual(["-p", "no:xdist"]);
    expect(workerArgs(["tests/test_big.py"], root, {})).toEqual(["-n", "auto"]);
  });
});

describe("PyPI freshness (mocked fetch)", () => {
  function fetchReturning(releases: Record<string, unknown>) {
    return async () => ({ ok: true, json: async () => ({ releases }) });
  }

  test("newest stable skips prereleases, empty and yanked releases", () => {
    const releases = {
      "2026.9.0": [{}],
      "2026.12.10": [],
      "2026.12.3": [{ yanked: true }],
      "2027.1.0b0": [{}],
      "2026.12.2": [{ yanked: true }, {}],
    } as Record<string, { yanked?: boolean }[]>;
    expect(newestStableFromReleases(releases)).toBe("2026.12.2");
  });

  test("a monthly release behind fails, after the suite runs", async () => {
    const root = makeRoot({ "requirements_test.txt": "pytest-homeassistant==2026.11.3\n" });
    const result = await latestPinIsNewest(root, fetchReturning({ "2026.12.2": [{}] }), () => {});
    expect(result).toBe(1);
  });

  test("a patch release behind only warns", async () => {
    const logs: string[] = [];
    const root = makeRoot({ "requirements_test.txt": "pytest-homeassistant==2026.12.1\n" });
    const result = await latestPinIsNewest(root, fetchReturning({ "2026.12.2": [{}] }), (m) => logs.push(m));
    expect(result).toBe(0);
    expect(logs.join("\n")).toContain("warning:");
  });

  test("on the newest release it passes; unreadable PyPI skips (string)", async () => {
    const root = makeRoot({ "requirements_test.txt": "pytest-homeassistant==2026.12.2\n" });
    expect(await latestPinIsNewest(root, fetchReturning({ "2026.12.2": [{}] }), () => {})).toBe(0);
    const offline = async () => {
      throw new Error("offline");
    };
    const skipped = await latestPinIsNewest(root, offline, () => {});
    expect(typeof skipped).toBe("string");
    expect(skipped).toContain("offline");
  });

  test("an invalid or duplicate pin fails", async () => {
    const root = makeRoot({ "requirements_test.txt": "pytest-homeassistant\n" });
    expect(await latestPinIsNewest(root, fetchReturning({ "2026.12.2": [{}] }), () => {})).toBe(1);
  });
});

describe("--ci runner", () => {
  function fakeLegs(results: Record<string, number | string>, ran: string[]) {
    const legs: Record<string, (extra: string[]) => number | string> = {};
    for (const name of allCiLegs()) {
      legs[name] = () => {
        ran.push(name);
        return results[name] ?? 0;
      };
    }
    return legs;
  }

  test("runs every leg and passes", async () => {
    const ran: string[] = [];
    const code = await runCi([], { legs: fakeLegs({}, ran), dirty: () => false, log: () => {} });
    expect(code).toBe(0);
    expect(ran).toEqual(allCiLegs());
  });

  test("runs every leg after a failure and fails", async () => {
    const ran: string[] = [];
    const code = await runCi([], { legs: fakeLegs({ hassfest: 1 }, ran), dirty: () => false, log: () => {} });
    expect(code).toBe(1);
    expect(ran).toEqual(allCiLegs());
  });

  test("a skipped leg is INCOMPLETE (exit 2), never green", async () => {
    const logs: string[] = [];
    const code = await runCi([], {
      legs: fakeLegs({ HACS: "Docker cannot run ghcr.io/hacs/action:main" }, []),
      dirty: () => false,
      log: (m) => logs.push(m),
    });
    expect(code).toBe(INCOMPLETE);
    expect(logs.join("\n")).toContain("HACS: SKIPPED (Docker cannot run");
  });
});

describe("arg parsing and --full order", () => {
  test("parseArgs: default full, modes mutually exclusive, -- passes through", () => {
    expect(parseArgs([])).toEqual({ mode: "full", extra: [], help: false });
    expect(parseArgs(["--ci", "--", "-q"])).toEqual({ mode: "ci", extra: ["-q"], help: false });
    expect(parseArgs(["--full", "--changed"]).error).toContain("multiple modes");
    expect(parseArgs(["--bogus"]).error).toContain("unknown option");
    expect(parseArgs(["--help"]).help).toBe(true);
  });

  test("--help exits 0 without running anything", async () => {
    expect(await main(["--help"], { log: () => {} })).toBe(0);
  });

  test("--full runs bun tests, ruff (with bandit S rules), mypy, then pytest", async () => {
    const root = makeRoot();
    const ran: string[] = [];
    let ruffArgs: string[] = [];
    const code = await main(["--full"], {
      root,
      log: () => {},
      tool: (name) => name,
      run: async (cmd) => {
        ran.push(cmd[1] === "test" ? "bun-test" : (cmd[0] ?? ""));
        if (cmd[0] === "ruff") ruffArgs = cmd;
        return 0;
      },
    });
    expect(code).toBe(0);
    expect(ran).toEqual(["bun-test", "ruff", "mypy", "pytest"]);
    expect(ruffArgs).toEqual(["ruff", "check", "--extend-select", "S", "."]);
  });

  test("a mypy failure stops before pytest", async () => {
    const root = makeRoot();
    const ran: string[] = [];
    const code = await main(["--full"], {
      root,
      log: () => {},
      tool: (name) => name,
      run: async (cmd) => {
        const label = cmd[1] === "test" ? "bun-test" : (cmd[0] ?? "");
        ran.push(label);
        return label === "mypy" ? 1 : 0;
      },
    });
    expect(code).toBe(1);
    expect(ran).not.toContain("pytest");
  });
});

describe("HACS leg", () => {
  test("the inline check covers the HACS file rules and builds the docker command", () => {
    expect(HACS_CHECK_PY).toContain("zip_release");
    expect(HACS_CHECK_PY).toContain("filename");
    expect(HACS_CHECK_PY).toContain("icon.png");
    expect(HACS_CHECK_PY).toContain("manifest.json");
    const cmd = hacsCommand("docker", "/repo-root", "/tmp/check.py");
    expect(cmd).toContain("--entrypoint");
    expect(cmd).toContain("python3");
    expect(cmd).toContain("/tmp/check.py:/check.py:ro");
    expect(cmd.join(" ")).not.toContain(["system", "df"].join(" "));
  });

  test("the repository really has the workflows the CI legs mirror", () => {
    expect(existsSync(join(ROOT, "scripts", "verify"))).toBe(true);
    expect(existsSync(join(ROOT, "scripts", "guard"))).toBe(true);
  });
});
