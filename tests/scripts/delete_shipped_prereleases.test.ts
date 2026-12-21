// Tests for scripts/delete_shipped_prereleases.ts: ancestor tags, squash-merged
// pull request branches, kept pre-releases, dry-run, and failure tolerance.
// A fake `gh` handles the unit cases; one integration case runs the real
// script in a temp git repo with a fake `gh` on PATH.
import { afterEach, describe, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { classifyPrerelease, main, parseArgs, DEFAULT_REPO } from "../../scripts/lib/prereleases.ts";
import type { CaptureResult } from "../../scripts/lib/process.ts";

const ROOT = join(import.meta.dir, "../..");
const SCRIPT = join(ROOT, "scripts", "delete_shipped_prereleases.ts");
const temps: string[] = [];

function tempDir(prefix: string): string {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  temps.push(dir);
  return dir;
}

afterEach(() => {
  for (const dir of temps.splice(0)) rmSync(dir, { recursive: true, force: true });
});

const ok = (stdout = ""): CaptureResult => ({ status: 0, stdout, stderr: "" });
const fail = (stderr = "boom"): CaptureResult => ({ status: 1, stdout: "", stderr });

type FakeOptions = {
  commits?: Record<string, string>; // tag -> sha
  ancestors?: Set<string>; // shas that are ancestors of the released commit
  pulls?: Record<string, unknown[]>; // sha -> PR list
  prereleaseTags?: string[];
  deleteFails?: Set<string>;
  listFails?: boolean;
};

function fakeRun(options: FakeOptions, deleted: string[]) {
  const commits = options.commits ?? {};
  const ancestors = options.ancestors ?? new Set<string>();
  return (cmd: string[]): CaptureResult => {
    const joined = cmd.join(" ");
    if (cmd[0] === "git" && cmd[1] === "rev-parse") {
      const ref = cmd[cmd.length - 1] ?? "";
      const tag = ref.replace("refs/tags/", "").replace("^{commit}", "");
      const sha = commits[tag];
      return sha ? ok(`${sha}\n`) : fail("unknown tag");
    }
    if (cmd[0] === "git" && cmd[1] === "merge-base") {
      return ancestors.has(cmd[3] ?? "") ? ok() : fail();
    }
    if (cmd[0] === "gh" && cmd[1] === "release" && cmd[2] === "list") {
      if (options.listFails) return fail("cannot list");
      const list = (options.prereleaseTags ?? []).map((tagName) => ({
        tagName,
        isPrerelease: true,
        isDraft: false,
      }));
      list.push({ tagName: "v9.9.9", isPrerelease: false, isDraft: false });
      list.push({ tagName: "v8.8.8-alpha.1", isPrerelease: true, isDraft: true });
      return ok(JSON.stringify(list));
    }
    if (cmd[0] === "gh" && cmd[1] === "api") {
      const sha = (cmd[2] ?? "").match(/commits\/([^/]+)\//)?.[1] ?? "";
      const pulls = options.pulls?.[sha];
      return pulls ? ok(JSON.stringify(pulls)) : fail("no such commit");
    }
    if (cmd[0] === "gh" && cmd[1] === "release" && cmd[2] === "delete") {
      const tag = cmd[3] ?? "";
      if (options.deleteFails?.has(tag)) return fail("delete denied");
      deleted.push(tag);
      return ok();
    }
    return fail(`unexpected command: ${joined}`);
  };
}

const SHA = {
  released: "d".repeat(40),
  ancestor: "a".repeat(40),
  branch: "b".repeat(40),
  open: "c".repeat(40),
  merge: "e".repeat(40),
};

function baseOptions(overrides: FakeOptions = {}): FakeOptions {
  return {
    commits: {
      "v1.0.0": SHA.released,
      "v1.0.0-alpha.1": SHA.ancestor,
      "v1.0.0-alpha.2": SHA.branch,
      "v1.0.0-alpha.3": SHA.open,
    },
    ancestors: new Set([SHA.ancestor, SHA.merge]),
    prereleaseTags: ["v1.0.0-alpha.1", "v1.0.0-alpha.2", "v1.0.0-alpha.3", "v1.0.0-alpha.9"],
    pulls: {
      [SHA.branch]: [{ number: 42, merged_at: "2026-12-01T00:00:00Z", merge_commit_sha: SHA.merge }],
      [SHA.open]: [{ number: 43, merged_at: null, merge_commit_sha: null }],
    },
    ...overrides,
  };
}

describe("parseArgs", () => {
  test("defaults to the Tauron repo, honours --dry-run/--repo/GH_REPO", () => {
    expect(parseArgs(["v1.0.0"])).toEqual({ tag: "v1.0.0", dryRun: false, repo: DEFAULT_REPO });
    expect(DEFAULT_REPO).toBe("Igloczek/better-tauron-elicznik");
    expect(parseArgs(["v1.0.0", "--dry-run", "--repo", "o/r"]).dryRun).toBe(true);
    expect(parseArgs(["v1.0.0"], { GH_REPO: "o/r" }).repo).toBe("o/r");
    expect(parseArgs([]).tag).toBeUndefined();
  });
});

describe("classifyPrerelease", () => {
  test("an ancestor tag shipped; a squash-merged branch shipped via its PR", () => {
    const deleted: string[] = [];
    const run = fakeRun(baseOptions(), deleted);
    expect(classifyPrerelease("v1.0.0-alpha.1", "o/r", "v1.0.0", SHA.released, run, () => {})).toEqual({
      action: "delete",
      why: "v1.0.0-alpha.1: shipped in v1.0.0",
    });
    expect(classifyPrerelease("v1.0.0-alpha.2", "o/r", "v1.0.0", SHA.released, run, () => {})).toEqual({
      action: "delete",
      why: "v1.0.0-alpha.2: pull request #42 shipped in v1.0.0",
    });
  });

  test("open and missing tags are kept", () => {
    const run = fakeRun(baseOptions(), []);
    expect(classifyPrerelease("v1.0.0-alpha.3", "o/r", "v1.0.0", SHA.released, run, () => {}).action).toBe("keep");
    expect(classifyPrerelease("v1.0.0-alpha.9", "o/r", "v1.0.0", SHA.released, run, () => {})).toEqual({
      action: "keep",
      why: "v1.0.0-alpha.9: tag not found, skipped",
    });
  });
});

describe("main (fake gh/git)", () => {
  test("dry-run reports without deleting", () => {
    const deleted: string[] = [];
    const logs: string[] = [];
    const code = main(["v1.0.0", "--dry-run"], { run: fakeRun(baseOptions(), deleted), log: (m) => logs.push(m) });
    expect(code).toBe(0);
    expect(deleted).toEqual([]);
    const out = logs.join("\n");
    expect(out).toContain("v1.0.0-alpha.1: shipped in v1.0.0, would delete");
    expect(out).toContain("pull request #42 shipped in v1.0.0, would delete");
    expect(out).toContain("v1.0.0-alpha.3: not in v1.0.0, kept");
    expect(out).not.toContain("v9.9.9");
    expect(out).not.toContain("v8.8.8-alpha.1");
  });

  test("a real run deletes the shipped ones and keeps the rest", () => {
    const deleted: string[] = [];
    const code = main(["v1.0.0"], { run: fakeRun(baseOptions(), deleted), log: () => {} });
    expect(code).toBe(0);
    expect(deleted).toEqual(["v1.0.0-alpha.1", "v1.0.0-alpha.2"]);
  });

  test("a failed deletion is logged, skipped, and still exits 0", () => {
    const deleted: string[] = [];
    const logs: string[] = [];
    const code = main(["v1.0.0"], {
      run: fakeRun(baseOptions({ deleteFails: new Set(["v1.0.0-alpha.1"]) }), deleted),
      log: (m) => logs.push(m),
    });
    expect(code).toBe(0);
    expect(deleted).toEqual(["v1.0.0-alpha.2"]);
    expect(logs.join("\n")).toContain("v1.0.0-alpha.1: deletion failed, skipped");
  });

  test("a missing released tag, a prerelease argument, and an unreadable list delete nothing", () => {
    expect(main(["v9.9.9"], { run: fakeRun(baseOptions(), []), log: () => {} })).toBe(0);
    const logs: string[] = [];
    expect(
      main(["v1.0.0-alpha.1"], { run: fakeRun(baseOptions(), []), log: (m) => logs.push(m) }),
    ).toBe(0);
    expect(logs.join("\n")).toContain("is a pre-release, nothing deleted");
    expect(main(["v1.0.0"], { run: fakeRun(baseOptions({ listFails: true }), []), log: () => {} })).toBe(0);
  });
});

function git(cwd: string, ...args: string[]): string {
  const result = spawnSync("git", args, { cwd, encoding: "utf8" });
  if (result.status !== 0) throw new Error(`git ${args.join(" ")} failed: ${result.stderr}`);
  return result.stdout.trim();
}

function commitFile(cwd: string, name: string, content: string, message: string): void {
  writeFileSync(join(cwd, name), content);
  git(cwd, "add", ".");
  git(cwd, "commit", "-qm", message);
}

describe("integration: real git repo + fake gh on PATH", () => {
  test("ancestor, squash-merged, open, missing, draft and stable tags", () => {
    const repo = tempDir("tauron-prerelease-repo-");
    git(repo, "init", "-q", "-b", "master");
    git(repo, "config", "user.email", "test@example.invalid");
    git(repo, "config", "user.name", "test");
    git(repo, "config", "commit.gpgsign", "false");
    commitFile(repo, "a.txt", "a\n", "a");
    git(repo, "tag", "v1.0.0-alpha.1");
    commitFile(repo, "b.txt", "b\n", "b");
    git(repo, "checkout", "-qb", "feature");
    commitFile(repo, "c.txt", "c\n", "feature work");
    git(repo, "tag", "v1.0.0-alpha.2");
    const branchSha = git(repo, "rev-parse", "refs/tags/v1.0.0-alpha.2^{commit}");
    git(repo, "checkout", "-q", "master");
    commitFile(repo, "c.txt", "c\n", "feature work (squash merged)");
    commitFile(repo, "d.txt", "d\n", "release");
    git(repo, "tag", "v1.0.0");
    const releasedSha = git(repo, "rev-parse", "refs/tags/v1.0.0^{commit}");
    git(repo, "checkout", "-qb", "open-work");
    commitFile(repo, "e.txt", "e\n", "open work");
    git(repo, "tag", "v1.0.0-alpha.3");
    const openSha = git(repo, "rev-parse", "refs/tags/v1.0.0-alpha.3^{commit}");
    git(repo, "checkout", "-q", "master");

    const fakeBin = join(repo, "fakebin");
    mkdirSync(fakeBin, { recursive: true });
    const ghLog = join(repo, "gh.log");
    const gh = [
      "#!/bin/sh",
      'echo "gh $@" >> "$GH_FAKE_LOG"',
      'if [ "$1" = release ] && [ "$2" = list ]; then',
      "cat <<'JSON'",
      "[",
      '{"tagName":"v1.0.0-alpha.1","isPrerelease":true,"isDraft":false},',
      '{"tagName":"v1.0.0-alpha.2","isPrerelease":true,"isDraft":false},',
      '{"tagName":"v1.0.0-alpha.3","isPrerelease":true,"isDraft":false},',
      '{"tagName":"v1.0.0-alpha.9","isPrerelease":true,"isDraft":false},',
      '{"tagName":"v1.0.0-alpha.4","isPrerelease":true,"isDraft":true},',
      '{"tagName":"v1.0.0","isPrerelease":false,"isDraft":false}',
      "]",
      "JSON",
      "exit 0",
      "fi",
      'if [ "$1" = api ]; then',
      `  case "$2" in *${branchSha}*) echo '[{"number":42,"merged_at":"2026-12-01T00:00:00Z","merge_commit_sha":"${releasedSha}"}]' ;; *${openSha}*) echo '[{"number":43,"merged_at":null,"merge_commit_sha":null}]' ;; *) echo '[]' ;; esac`,
      "  exit 0",
      "fi",
      'if [ "$1" = release ] && [ "$2" = delete ]; then',
      '  if [ "$3" = v1.0.0-alpha.1 ]; then echo "denied" >&2; exit 1; fi',
      "  exit 0",
      "fi",
      "exit 0",
      "",
    ].join("\n");
    writeFileSync(join(fakeBin, "gh"), gh);
    chmodSync(join(fakeBin, "gh"), 0o755);

    const env = {
      ...process.env,
      PATH: `${fakeBin}:${process.env.PATH ?? ""}`,
      GH_FAKE_LOG: ghLog,
    };
    const bun = process.execPath;

    const dry = spawnSync(bun, [SCRIPT, "v1.0.0", "--dry-run"], { cwd: repo, env, encoding: "utf8" });
    expect(dry.status).toBe(0);
    expect(dry.stdout).toContain("v1.0.0-alpha.1: shipped in v1.0.0, would delete");
    expect(dry.stdout).toContain("pull request #42 shipped in v1.0.0, would delete");
    expect(dry.stdout).toContain("v1.0.0-alpha.3: not in v1.0.0, kept");
    expect(dry.stdout).toContain("v1.0.0-alpha.9: tag not found, skipped");
    expect(dry.stdout).not.toContain("v1.0.0-alpha.4");

    const real = spawnSync(bun, [SCRIPT, "v1.0.0"], { cwd: repo, env, encoding: "utf8" });
    expect(real.status).toBe(0);
    expect(real.stdout).toContain("v1.0.0-alpha.1: deletion failed, skipped");
    expect(real.stdout).toContain(
      "v1.0.0-alpha.2: pull request #42 shipped in v1.0.0, deleted",
    );
    const log = readFileSync(ghLog, "utf8");
    expect(log).toContain("release delete v1.0.0-alpha.2");
    expect(log).not.toContain("release delete v1.0.0-alpha.3");
    expect(log).not.toContain("release delete v1.0.0-alpha.9");
  }, 30_000);
});
