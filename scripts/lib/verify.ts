// Canonical local verification: the same checks CI runs, in Bun + TypeScript.
//
//     scripts/verify            same as --full
//     scripts/verify --full     bun script tests, oss checks, ruff check ., mypy
//                               and the whole pytest suite (what CI runs)
//     scripts/verify --changed  the above, with only the pytest files related
//                               to changes against VERIFY_BASE (default
//                               origin/master); any core/integration/helper
//                               change runs the full suite
//     scripts/verify --ci       every check CI runs on a push, before pushing:
//                               --full on the latest Home Assistant (.venv) and
//                               on the minimum one (.venv-ha-min), hassfest
//                               and the HACS checks (in their Docker images).
//                               Both venvs are built/kept in step with the
//                               requirements as CI installs them (needs uv).
//                               The latest leg also fails while PyPI has a
//                               newer monthly pytest-homeassistant than pinned
//                               (a newer patch only warns). A leg whose tool
//                               is missing, Docker included, or a PyPI that
//                               cannot be read, is SKIPPED and the run is
//                               INCOMPLETE (exit 2), never green.
//
// Tools come from VERIFY_VENV, else .venv/bin when present, else PATH.
// Extra arguments after "--" go to pytest. VERIFY_WORKERS overrides the xdist
// worker count ("0" runs serially); VERIFY_BASE overrides the base ref. On
// Linux, pytest's temporary files go to a private directory under /dev/shm
// that is removed afterwards (VERIFY_SHM=0 keeps the caller's TMPDIR).
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { accessSync, constants } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { dockerImage } from "./docker.ts";
import { runHacsLeg } from "./hacs_leg.ts";
import { runCapture, runInherited, whichCommand, type InheritedRunner } from "./process.ts";
import {
  latestPinIsNewest,
  requirementsForLeg,
  type FetchLike,
  type HaLeg,
  type LogFn,
} from "./requirements.ts";

export const INTEGRATION = "custom_components/better_tauron_elicznik/";
export const VENVS: Record<HaLeg, string> = { latest: ".venv", minimum: ".venv-ha-min" };
export const HASSFEST_IMAGE =
  "ghcr.io/home-assistant/hassfest@sha256:26397c976eabb4f614cb11359c84afab05eb17c53b633a0ef4a891e00c5fdc94"; // what home-assistant/actions/hassfest runs, digest-pinned
export const INCOMPLETE = 2; // exit status of a --ci run with a skipped leg
export const PARALLEL_MIN_BYTES = 40_000;

// A change to any of these can affect every test: run the full suite. Everything
// under INTEGRATION does too: most tests reach a module only through Home
// Assistant setup and config flows, never by name, so no file-name mapping can
// tell which tests cover it.
export const CORE_FILES = new Set([
  "pyproject.toml",
  "requirements_test.txt",
  "requirements_test_min.txt",
  ".python-version",
  "scripts/verify",
  "scripts/guard",
  "scripts/delete_shipped_prereleases.ts",
  ".github/workflows/tests.yml",
  "hacs.json",
  "tests/conftest.py",
]);

// --ci: the local leg for each workflow that checks a push (tests/scripts keeps
// this in step with .github/workflows), in the order they run.
export const CI_WORKFLOWS: Record<string, string[]> = {
  "hassfest.yaml": ["hassfest"],
  "hacs.yaml": ["HACS"],
  "tests.yml": ["Home Assistant latest", "Home Assistant minimum"],
};

export const VERIFY_HELP = `scripts/verify — canonical local verification (the same checks CI runs)

    scripts/verify            same as --full
    scripts/verify --full     bun test tests/scripts, oss checks (when .agent/oss
                              is present), ruff check ., mypy and the full pytest
                              suite (what CI runs)
    scripts/verify --changed  only the tests related to files changed against
                              VERIFY_BASE (default origin/master); core,
                              integration and test-helper changes run the full
                              suite
    scripts/verify --ci       everything CI checks on a push: --full on the
                              latest (.venv) and minimum (.venv-ha-min) Home
                              Assistant legs, hassfest and HACS in Docker, and
                              the PyPI freshness check on the latest pin. A
                              skipped/missing leg is INCOMPLETE (exit 2).

Extra arguments after "--" go to pytest. Tools come from VERIFY_VENV, else
.venv/bin, else PATH. VERIFY_WORKERS=0 runs pytest serially. On Linux pytest
temp files go to a private /dev/shm directory (VERIFY_SHM=0 disables).`;

export function repoRoot(): string {
  return resolve(dirname(fileURLToPath(import.meta.url)), "../..");
}

export type VerifyDeps = {
  root?: string;
  env?: Record<string, string | undefined>;
  log?: LogFn;
  run?: InheritedRunner;
  tool?: (name: string) => string;
  fetch?: FetchLike;
  legs?: Record<string, (extra: string[]) => Promise<number | string> | number | string>;
  dirty?: () => boolean;
};

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// VERIFY_VENV wins when set, else .venv/bin, else PATH (CI installs into the
// environment). Throws with the one-time setup command when a tool is missing.
export function resolveTool(name: string, root: string, env: Record<string, string | undefined>): string {
  const venv = env.VERIFY_VENV ? resolve(root, env.VERIFY_VENV) : join(root, ".venv");
  const candidate = join(venv, "bin", name);
  if (existsSync(candidate)) return candidate;
  const found = whichCommand(name, env);
  if (found) return found;
  throw new Error(
    `verify: '${name}' not found. Set up the venv once:\n` +
      "  uv python install 3.14 && uv venv -p 3.14 --managed-python .venv " +
      "&& uv pip install -p .venv -r requirements_test.txt",
  );
}

function gitChangedFiles(root: string, baseRef: string): string[] | null {
  try {
    const baseResult = runCapture(["git", "merge-base", baseRef, "HEAD"], { cwd: root });
    if (baseResult.status !== 0) return null;
    const base = baseResult.stdout.trim();
    // Committed and working-tree changes; without rename detection a renamed
    // file lists both its old and new path.
    const diff = runCapture(["git", "diff", "-z", "--no-renames", "--name-only", base], { cwd: root });
    if (diff.status !== 0) return null;
    const untracked = runCapture(["git", "ls-files", "-z", "--others", "--exclude-standard"], { cwd: root });
    if (untracked.status !== 0) return null;
    const files = new Set([...diff.stdout.split("\0"), ...untracked.stdout.split("\0")].filter(Boolean));
    return [...files].sort();
  } catch {
    return null;
  }
}

export function changedFiles(root: string, baseRef: string): string[] | null {
  return gitChangedFiles(root, baseRef);
}

export function pythonTestFiles(root: string): string[] {
  const testsDir = join(root, "tests");
  if (!existsSync(testsDir)) return [];
  // This repository's verify tests live in tests/scripts (Bun) and name many
  // repository paths as data; a same-named python test would too.
  return readdirSync(testsDir)
    .filter((name) => /^test_.*\.py$/.test(name) && name !== "test_verify_script.py")
    .sort()
    .map((name) => `tests/${name}`);
}

export function testsMentioning(root: string, patterns: string[]): Set<string> {
  if (patterns.length === 0) return new Set();
  const regex = new RegExp(patterns.join("|"));
  const found = new Set<string>();
  for (const path of pythonTestFiles(root)) {
    let content = "";
    try {
      content = readFileSync(join(root, path), "utf8");
    } catch {
      content = "";
    }
    const name = path.slice("tests/".length);
    if (regex.test(name) || regex.test(content)) found.add(path);
  }
  return found;
}

function parentBasename(path: string): string {
  const segments = path.split("/");
  return segments.length > 1 ? (segments[segments.length - 2] ?? "") : "";
}

function baseName(path: string): string {
  const segments = path.split("/");
  return segments[segments.length - 1] ?? path;
}

// Test files for one changed file; null means run the full suite.
export function relatedTests(path: string, root: string): Set<string> | null {
  if (CORE_FILES.has(path) || path.startsWith("scripts/lib/")) return null;
  if (path.startsWith(INTEGRATION)) return null;
  if (path.startsWith("tests/")) {
    if (path.startsWith("tests/scripts/")) return new Set(); // covered by `bun test tests/scripts`
    const name = path.slice("tests/".length);
    if (/^test_[^/]+\.py$/.test(name)) {
      return existsSync(join(root, path)) ? new Set([path]) : new Set();
    }
    return null; // conftest, harness, fakes and fixtures are shared by many tests
  }
  // Scripts, docs and workflows: tests that open the file or its directory by
  // name (release.yaml, CHANGELOG.md). This script's own test names many paths
  // as data and is excluded by testsMentioning/pythonTestFiles.
  const patterns = [escapeRegExp(baseName(path))];
  const parent = parentBasename(path);
  if (parent !== "" && parent !== "scripts") patterns.push(escapeRegExp(parent));
  const tests = testsMentioning(root, patterns);
  if (tests.size === 0 && path.endsWith(".py")) return null; // unmapped Python could be imported anywhere
  return tests;
}

// Test files to run for --changed; null means the full suite.
export function selectTests(
  root: string,
  baseRef: string,
  log: LogFn = console.log,
): string[] | null {
  const files = changedFiles(root, baseRef);
  if (files === null) {
    log(`verify: cannot diff against ${baseRef}; running the full suite`);
    return null;
  }
  const selected = new Set<string>();
  for (const path of files) {
    const tests = relatedTests(path, root);
    if (tests === null) {
      log(`verify: ${path} needs the full suite`);
      return null;
    }
    for (const test of tests) selected.add(test);
  }
  return [...selected].sort();
}

export function workerArgs(
  tests: string[] | null,
  root: string,
  env: Record<string, string | undefined>,
): string[] {
  const override = env.VERIFY_WORKERS;
  if (override !== undefined) return override === "0" ? ["-p", "no:xdist"] : ["-n", override];
  if (tests !== null) {
    let bytes = 0;
    for (const test of tests) {
      try {
        bytes += statSync(join(root, test)).size;
      } catch {
        // a selected-but-missing file counts as zero
      }
    }
    // Smaller selections run serially: starting xdist workers costs more.
    if (bytes < PARALLEL_MIN_BYTES) return ["-p", "no:xdist"];
  }
  return ["-n", "auto"];
}

async function runPytest(
  tests: string[] | null,
  extra: string[],
  deps: Required<Pick<VerifyDeps, "root" | "env" | "run" | "tool">>,
): Promise<number> {
  const env: Record<string, string | undefined> = { ...deps.env };
  let tmp: string | null = null;
  const shm = "/dev/shm";
  const useShm = deps.env.VERIFY_SHM !== "0";
  if (useShm && process.platform === "linux" && existsSync(shm)) {
    try {
      accessSync(shm, constants.W_OK);
      tmp = mkdtempSync(join(shm, "verify-"));
      env.TMPDIR = tmp;
    } catch {
      tmp = null;
    }
  }
  try {
    return await deps.run([deps.tool("pytest"), ...workerArgs(tests, deps.root, deps.env), ...(tests ?? []), ...extra], {
      cwd: deps.root,
      env,
    });
  } finally {
    if (tmp) rmSync(tmp, { recursive: true, force: true });
  }
}

export type EnsureVenvResult = { ok: true; venv: string } | { ok: false; skip: string };

// The venv for one test leg, (re)built when the requirements changed; a skip
// result is the reason for --ci (missing uv or a failed install).
export async function ensureVenv(
  leg: HaLeg,
  root: string,
  deps: VerifyDeps = {},
): Promise<EnsureVenvResult> {
  const env = deps.env ?? process.env;
  const log = deps.log ?? console.log;
  const run = deps.run ?? runInherited;
  const venv = join(root, VENVS[leg]);
  let python: string;
  let wanted: string;
  try {
    python = readFileSync(join(root, ".python-version"), "utf8").trim();
    wanted = requirementsForLeg(root, leg);
  } catch (error) {
    return {
      ok: false,
      skip: `cannot read the requirements for ${VENVS[leg]}: ${error instanceof Error ? error.message : String(error)}`,
    };
  }
  const marker = `# python ${python}\n${wanted}`;
  const stamp = join(venv, "verify-requirements.txt");
  try {
    if (
      existsSync(stamp) &&
      readFileSync(stamp, "utf8") === marker &&
      existsSync(join(venv, "bin", "pytest"))
    ) {
      return { ok: true, venv };
    }
  } catch {
    // rebuild below
  }
  const uv = whichCommand("uv", env);
  if (uv === null) {
    return { ok: false, skip: `uv is not installed, so ${VENVS[leg]} cannot match requirements_test*.txt` };
  }
  log(`verify: building ${VENVS[leg]} for Home Assistant ${leg}`);
  let status = await run([uv, "venv", "-q", "--clear", "-p", python, "--managed-python", venv], { cwd: root });
  if (status === 0) {
    // A pip-style -r file, so CI's composition installs the same set.
    const requested = join(venv, "requirements.txt");
    writeFileSync(requested, wanted, "utf8");
    status = await run([uv, "pip", "install", "-q", "-p", venv, "-r", requested], { cwd: root });
  }
  if (status !== 0) {
    return { ok: false, skip: `installing the requirements into ${VENVS[leg]} failed (exit ${status})` };
  }
  writeFileSync(stamp, marker, "utf8");
  return { ok: true, venv };
}

export function testLeg(leg: HaLeg, deps: VerifyDeps = {}) {
  const root = deps.root ?? repoRoot();
  const env = deps.env ?? process.env;
  const run = deps.run ?? runInherited;
  const log = deps.log ?? console.log;
  return async (extra: string[]): Promise<number | string> => {
    const ensured = await ensureVenv(leg, root, deps);
    if (!ensured.ok) return ensured.skip;
    const bun = whichCommand("bun", env) ?? process.execPath;
    const status = await run([bun, join(root, "scripts", "verify"), "--full", "--", ...extra], {
      cwd: root,
      env: { ...env, VERIFY_VENV: ensured.venv },
    });
    if (status !== 0 || leg !== "latest") return status;
    return await latestPinIsNewest(root, deps.fetch, log);
  };
}

export async function hassfestLeg(deps: VerifyDeps = {}): Promise<number | string> {
  const root = deps.root ?? repoRoot();
  const docker = dockerImage(HASSFEST_IMAGE, deps);
  if (docker === null) return `Docker cannot run ${HASSFEST_IMAGE}`;
  const run = deps.run ?? runInherited;
  return await run([docker, "run", "--rm", "-v", `${root}:/github/workspace:ro`, HASSFEST_IMAGE], { cwd: root });
}

export function ciLegs(deps: VerifyDeps = {}): Record<string, (extra: string[]) => Promise<number | string>> {
  return {
    hassfest: async () => await hassfestLeg(deps),
    HACS: async () => await runHacsLeg(deps.root ?? repoRoot(), deps),
    "Home Assistant latest": testLeg("latest", deps),
    "Home Assistant minimum": testLeg("minimum", deps),
  };
}

export function allCiLegs(workflows: Record<string, string[]> = CI_WORKFLOWS): string[] {
  return Object.values(workflows).flat();
}

function defaultDirty(root: string): boolean {
  try {
    const result = runCapture(["git", "status", "--porcelain", "--untracked-files=normal"], { cwd: root });
    return result.status === 0 && result.stdout.trim() !== "";
  } catch {
    return false;
  }
}

// Every leg, even after a failure, so one run shows all CI would report.
// Exit 0 pass, 1 any leg failed, 2 INCOMPLETE when a leg was skipped.
export async function runCi(extra: string[], deps: VerifyDeps = {}): Promise<number> {
  const root = deps.root ?? repoRoot();
  const log = deps.log ?? console.log;
  const started = Date.now();
  const dirty = deps.dirty ? deps.dirty() : defaultDirty(root);
  if (dirty) {
    log("verify: uncommitted changes; CI checks the committed head, so commit before the final run");
  }
  const legs = deps.legs ?? ciLegs(deps);
  const results = new Map<string, number | string>();
  for (const name of allCiLegs()) {
    log(`verify: === ${name} ===`);
    const leg = legs[name];
    results.set(name, leg ? await leg(extra) : `no local leg for ${name}`);
  }
  log(`verify: --ci summary (${((Date.now() - started) / 1000).toFixed(1)}s)`);
  let failed = false;
  let skipped = false;
  for (const [name, result] of results) {
    if (result === 0) {
      log(`  ${name}: passed`);
    } else if (typeof result === "string") {
      skipped = true;
      log(`  ${name}: SKIPPED (${result})`);
    } else {
      failed = true;
      log(`  ${name}: FAILED`);
    }
  }
  if (failed) {
    log("verify: --ci FAILED: CI would be red; do not push");
    return 1;
  }
  if (skipped) {
    log("verify: --ci INCOMPLETE: a skipped leg is not green; do not push until it runs");
    return INCOMPLETE;
  }
  log("verify: --ci passed: everything CI checks is green on this head");
  return 0;
}

export type ParsedArgs = { mode: "full" | "changed" | "ci"; extra: string[]; help: boolean; error?: string };

export function parseArgs(argv: string[]): ParsedArgs {
  let mode: ParsedArgs["mode"] = "full";
  let explicit = false;
  let help = false;
  const extra: string[] = [];
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i] as string;
    if (arg === "--") {
      extra.push(...argv.slice(i + 1));
      break;
    }
    if (arg === "--full" || arg === "--changed" || arg === "--ci") {
      if (explicit) return { mode, extra, help, error: `multiple modes given (${arg})` };
      explicit = true;
      mode = arg.slice(2) as ParsedArgs["mode"];
    } else if (arg === "--help" || arg === "-h") {
      help = true;
    } else if (arg.startsWith("-")) {
      return { mode, extra, help, error: `unknown option ${arg}` };
    } else {
      extra.push(arg);
    }
  }
  return { mode, extra, help };
}

export async function main(argv: string[] = process.argv.slice(2), deps: VerifyDeps = {}): Promise<number> {
  const root = deps.root ?? repoRoot();
  const env = deps.env ?? process.env;
  const log = deps.log ?? console.log;
  const run = deps.run ?? runInherited;
  const tool = deps.tool ?? ((name: string) => resolveTool(name, root, env));
  const parsed = parseArgs(argv);
  if (parsed.help) {
    log(VERIFY_HELP);
    return 0;
  }
  if (parsed.error) {
    console.error(`verify: ${parsed.error}\n\n${VERIFY_HELP}`);
    return 2;
  }
  if (parsed.mode === "ci") return await runCi(parsed.extra, deps);

  const started = Date.now();
  const baseRef = env.VERIFY_BASE ?? "origin/master";
  let tests: string[] | null = null;
  let partial = false;
  try {
    const bun = whichCommand("bun", env) ?? process.execPath;
    let status = await run([bun, "test", "tests/scripts"], { cwd: root });
    if (status === 0 && existsSync(join(root, ".agent", "oss"))) {
      status = await run([bun, ".agent/oss/bin/oss_check.ts"], { cwd: root });
      if (status === 0) status = await run([bun, ".agent/oss/bin/oss_faq.ts", "--check"], { cwd: root });
    } else if (status === 0) {
      log("verify: warning: .agent/oss not present; skipping oss checks while bootstrapping");
    }
    if (status === 0) status = await run([tool("ruff"), "check", "--extend-select", "S", "."], { cwd: root });
    if (status === 0) status = await run([tool("mypy")], { cwd: root });
    if (status === 0) {
      const selected = parsed.mode === "changed" ? selectTests(root, baseRef, log) : null;
      if (parsed.mode === "changed" && selected !== null && selected.length === 0 && parsed.extra.length === 0) {
        log("verify: no test-related changes; lint and type check only");
        tests = [];
      } else {
        // Extra pytest arguments with an empty selection: the whole suite.
        tests = selected === null || selected.length === 0 ? null : selected;
        partial = parsed.mode === "changed" && selected !== null && selected.length > 0;
        status = await runPytest(tests, parsed.extra, { root, env, run, tool });
      }
    }
    const verdict = status === 0 ? "passed" : "FAILED";
    const scope = partial && tests !== null ? `changed (${tests.length} test files)` : "full";
    log(`verify: ${scope} ${verdict} in ${((Date.now() - started) / 1000).toFixed(1)}s`);
    if (partial && status === 0) log("verify: a partial run; run scripts/verify --ci before pushing");
    return status;
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error));
    return 1;
  }
}
