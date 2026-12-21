// Regression guard: run before every alpha and stable release, on the exact
// commit.
//
//     scripts/guard [BASE]    BASE defaults to origin/master; for a stable
//                             release pass the last stable tag, for an alpha
//                             the default branch
//
// 1. The real-path tests: the code paths users hit, driven through Home
//    Assistant against the fake eLicznik / recorded answer shapes.
// 2. Changed code is covered: `scripts/verify --full` with coverage, then
//    every executable line of the integration changed since the merge base
//    with BASE must have run in some test.
//
// Exit status: 0 passed, 1 failed, 2 the check could not run (fails closed —
// success is never printed when git or coverage cannot run).
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { isAbsolute, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { runCapture, runInherited, type InheritedRunner } from "./process.ts";

export const INTEGRATION = "custom_components/better_tauron_elicznik/";
export const DEFAULT_BASE = "origin/master";
export const CANNOT_RUN = 2;

// The tests that exercise what users run end to end, not our own helpers in
// isolation. Every listed file must exist, or the guard cannot run.
export const REAL_PATH_TESTS = [
  "tests/test_auth_parsing.py",
  "tests/test_client_cache.py",
  "tests/test_coordinator_sensor.py",
  "tests/test_config_flow.py",
  "tests/test_migration.py",
  "tests/test_statistics.py",
  "tests/test_diagnostics_services.py",
  "tests/test_secrets_logs.py",
  "tests/test_metadata_docs.py",
  "tests/test_security.py",
];

const HUNK = /^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@/;

export class CannotRun extends Error {}

export type LogFn = (message: string) => void;

export type GuardDeps = {
  root?: string;
  log?: LogFn;
  run?: InheritedRunner;
  getChanges?: (base: string, root: string) => Map<string, Set<number>>;
};

export function repoRoot(): string {
  return resolve(dirname(fileURLToPath(import.meta.url)), "../..");
}

// {path: added or changed line numbers in the new file} from a `git diff -U0`.
// Pure deletions add nothing; a deleted file (+++ /dev/null) is not listed.
export function changedLines(diff: string): Map<string, Set<number>> {
  const lines = new Map<string, Set<number>>();
  let path: string | null = null;
  for (const line of diff.split("\n")) {
    if (line.startsWith("+++ ")) {
      const target = line.slice(4);
      path = target.startsWith("b/") ? target.slice(2) : null;
      if (path !== null && !lines.has(path)) lines.set(path, new Set());
    } else if (path !== null) {
      const match = HUNK.exec(line);
      if (match) {
        const start = Number(match[1]);
        const count = match[2] === undefined ? 1 : Number(match[2]);
        const found = lines.get(path) as Set<number>;
        for (let n = start; n < start + count; n++) found.add(n);
      }
    }
  }
  return new Map([...lines].filter(([, found]) => found.size > 0));
}

function git(root: string, args: string[]): string {
  const result = runCapture(["git", ...args], { cwd: root });
  if (result.status !== 0) {
    throw new CannotRun(`git ${args.join(" ")} failed: ${result.stderr.trim() || result.stdout.trim()}`);
  }
  return result.stdout;
}

export function integrationChanges(base: string, root: string): Map<string, Set<number>> {
  const mergeBase = git(root, ["merge-base", base, "HEAD"]).trim();
  const diff = git(root, [
    "diff",
    "-U0",
    "--no-ext-diff",
    "--no-color",
    mergeBase,
    "--",
    `${INTEGRATION}*.py`,
  ]);
  return changedLines(diff);
}

export type CoverageFile = { missing_lines?: number[]; executed_lines?: number[] };
export type CoverageReport = { files: Record<string, CoverageFile> };

function normalizeCoveragePath(name: string, root: string): string {
  const rel = isAbsolute(name) ? relative(root, name) : name;
  return rel.split("\\").join("/");
}

// Changed lines coverage counts as executable but no test ran. A changed file
// coverage never measured (never imported by any test) counts every changed
// line. Coverage keys may be absolute or repo-relative.
export function uncovered(
  changes: Map<string, Set<number>>,
  coverage: CoverageReport,
  root: string,
): Map<string, number[]> {
  const files = new Map<string, CoverageFile>();
  for (const [name, data] of Object.entries(coverage.files ?? {})) {
    files.set(normalizeCoveragePath(name, root), data);
  }
  const found = new Map<string, number[]>();
  for (const path of [...changes.keys()].sort()) {
    const lines = changes.get(path) as Set<number>;
    const data = files.get(path);
    const missed = data ? [...lines].filter((line) => (data.missing_lines ?? []).includes(line)) : [...lines];
    missed.sort((a, b) => a - b);
    if (missed.length > 0) found.set(path, missed);
  }
  return found;
}

export function ranges(numbers: number[]): string {
  const parts: string[] = [];
  for (const number of numbers) {
    const last = parts[parts.length - 1];
    if (last !== undefined && Number(last.split("-").pop()) === number - 1) {
      parts[parts.length - 1] = `${last.split("-")[0]}-${number}`;
    } else {
      parts.push(String(number));
    }
  }
  return parts.join(", ");
}

export async function main(argv: string[] = process.argv.slice(2), deps: GuardDeps = {}): Promise<number> {
  const root = deps.root ?? repoRoot();
  const log = deps.log ?? console.log;
  const run = deps.run ?? runInherited;
  const getChanges = deps.getChanges ?? ((base: string, r: string) => integrationChanges(base, r));
  const base = argv[0] ?? DEFAULT_BASE;
  const verify = join(root, "scripts", "verify");

  let changes: Map<string, Set<number>>;
  try {
    const missing = REAL_PATH_TESTS.filter((test) => !existsSync(join(root, test)));
    if (missing.length > 0) {
      throw new CannotRun(`real-path tests listed in scripts/guard are missing: ${missing.join(", ")}`);
    }
    changes = getChanges(base, root);
  } catch (error) {
    if (error instanceof CannotRun) {
      log(`guard: cannot run: ${error.message}`);
      return CANNOT_RUN;
    }
    throw error;
  }

  log(`guard: real-path tests (${REAL_PATH_TESTS.length} files)`);
  if ((await run([verify, "--full", "--", ...REAL_PATH_TESTS], { cwd: root })) !== 0) {
    log("guard: FAILED: a real-path test failed");
    return 1;
  }

  if (changes.size === 0) {
    log(`guard: passed (no integration code changed since ${base})`);
    return 0;
  }

  let coverage: CoverageReport | null = null;
  let tmp: string | null = null;
  try {
    tmp = mkdtempSync(join(tmpdir(), "guard-"));
    const report = join(tmp, "coverage.json");
    const cov = [`--cov=${INTEGRATION.replace(/\/$/, "")}`, `--cov-report=json:${report}`, "-q"];
    log(`guard: changed code since ${base} must be covered`);
    if ((await run([verify, "--full", "--", ...cov], { cwd: root })) !== 0) {
      log("guard: FAILED: the suite failed");
      return 1;
    }
    try {
      coverage = JSON.parse(readFileSync(report, "utf8")) as CoverageReport;
    } catch (error) {
      log(`guard: cannot run: no coverage report (${error instanceof Error ? error.message : String(error)})`);
      return CANNOT_RUN;
    }
  } finally {
    if (tmp) rmSync(tmp, { recursive: true, force: true });
  }

  const missed = uncovered(changes, coverage as CoverageReport, root);
  if (missed.size > 0) {
    log("guard: FAILED: changed lines no test runs:");
    for (const [path, lines] of missed) log(`  ${path}: ${ranges(lines)}`);
    return 1;
  }
  const changedCount = [...changes.values()].reduce((sum, lines) => sum + lines.size, 0);
  log(`guard: passed (${changedCount} changed lines in ${changes.size} files covered)`);
  return 0;
}
