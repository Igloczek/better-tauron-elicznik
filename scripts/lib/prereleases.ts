// Delete the pre-releases a stable release has shipped: the GitHub release and
// its tag. Ported from the Xiaomi Python script to Bun + TypeScript.
//
// Run by `.github/workflows/release.yaml` after a stable (non-prerelease)
// release is published. A pre-release is shipped when either:
//
// - its tagged commit is an ancestor of (or equal to) the released commit
//   (`git merge-base --is-ancestor <pre-release commit> <release commit>`); or
// - it was built from a pull request branch and that pull request is merged
//   with its `merge_commit_sha` an ancestor of the released commit. A squash
//   merge puts a new commit on the default branch, so the branch commit
//   itself never is.
//
// A pre-release whose pull request is still open, was closed unmerged, is
// missing locally, or cannot be looked up is kept. Stable releases are never
// touched. A failed deletion is logged and skipped; the script always exits
// 0 so it can never fail the release job.
//
// Needs a clone with full history and tags (`fetch-depth: 0`) and an
// authenticated `gh` (PATH, `GH_TOKEN` in CI).
import { runCapture, type CaptureResult } from "./process.ts";

export const DEFAULT_REPO = "Igloczek/better-tauron-elicznik";

export type CaptureFn = (cmd: string[]) => CaptureResult;
export type LogFn = (message: string) => void;

export type PrereleaseDeps = {
  cwd?: string;
  env?: Record<string, string | undefined>;
  log?: LogFn;
  run?: CaptureFn;
};

function defaultRun(deps: PrereleaseDeps): CaptureFn {
  return (cmd) => runCapture(cmd, { cwd: deps.cwd, env: deps.env });
}

export function commitOf(tag: string, run: CaptureFn): string | null {
  const result = run(["git", "rev-parse", "--verify", "--quiet", `refs/tags/${tag}^{commit}`]);
  if (result.status !== 0) return null;
  return result.stdout.trim() || null;
}

export function isAncestor(commit: string, of: string, run: CaptureFn): boolean {
  return run(["git", "merge-base", "--is-ancestor", commit, of]).status === 0;
}

type PullRequest = { number?: number; merged_at?: string | null; merge_commit_sha?: string | null };

export function mergedPullRequest(
  repo: string,
  commit: string,
  released: string,
  run: CaptureFn,
  log: LogFn = console.log,
): number | null {
  const result = run(["gh", "api", `repos/${repo}/commits/${commit}/pulls`]);
  if (result.status !== 0) {
    log(`${commit.slice(0, 12)}: cannot look up its pull request: ${result.stderr.trim()}`);
    return null;
  }
  let pulls: PullRequest[];
  try {
    pulls = JSON.parse(result.stdout) as PullRequest[];
  } catch {
    log(`${commit.slice(0, 12)}: cannot parse its pull request answer`);
    return null;
  }
  for (const pull of pulls) {
    const merge = pull.merge_commit_sha;
    if (pull.merged_at && merge && isAncestor(merge, released, run)) {
      return pull.number ?? null;
    }
  }
  return null;
}

export type ReleaseEntry = { tagName?: string; isPrerelease?: boolean; isDraft?: boolean };

export function preReleases(repo: string, run: CaptureFn, log: LogFn = console.log): string[] | null {
  const result = run([
    "gh",
    "release",
    "list",
    "-R",
    repo,
    "--limit",
    "1000",
    "--json",
    "tagName,isPrerelease,isDraft",
  ]);
  if (result.status !== 0) {
    log(`cannot list releases: ${result.stderr.trim()}`);
    return null;
  }
  let releases: ReleaseEntry[];
  try {
    releases = JSON.parse(result.stdout) as ReleaseEntry[];
  } catch {
    log("cannot parse the release list");
    return null;
  }
  return releases
    .filter((release) => release.isPrerelease && !release.isDraft && typeof release.tagName === "string")
    .map((release) => release.tagName as string);
}

export type PrereleaseDecision =
  | { action: "delete"; why: string }
  | { action: "keep"; why: string };

// Why a pre-release tag is kept or deleted, for one candidate tag. Exported
// for tests; `main` applies the decision (dry-run / real deletion).
export function classifyPrerelease(
  tag: string,
  repo: string,
  releasedTag: string,
  released: string,
  run: CaptureFn,
  log: LogFn = console.log,
): PrereleaseDecision {
  const commit = commitOf(tag, run);
  if (commit === null) return { action: "keep", why: `${tag}: tag not found, skipped` };
  if (isAncestor(commit, released, run)) {
    return { action: "delete", why: `${tag}: shipped in ${releasedTag}` };
  }
  const number = mergedPullRequest(repo, commit, released, run, log);
  if (number !== null) {
    return { action: "delete", why: `${tag}: pull request #${number} shipped in ${releasedTag}` };
  }
  return { action: "keep", why: `${tag}: not in ${releasedTag}, kept` };
}

export type ParsedPrereleaseArgs = { tag?: string; dryRun: boolean; repo: string; error?: string };

export function parseArgs(argv: string[], env: Record<string, string | undefined> = process.env): ParsedPrereleaseArgs {
  let tag: string | undefined;
  let dryRun = false;
  let repo = env.GH_REPO || DEFAULT_REPO;
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i] as string;
    if (arg === "--dry-run") {
      dryRun = true;
    } else if (arg === "--repo") {
      const value = argv[i + 1];
      if (!value) return { tag, dryRun, repo, error: "--repo needs a value (owner/name)" };
      repo = value;
      i++;
    } else if (arg.startsWith("--repo=")) {
      repo = arg.slice("--repo=".length);
    } else if (arg.startsWith("-")) {
      return { tag, dryRun, repo, error: `unknown option ${arg}` };
    } else if (tag === undefined) {
      tag = arg;
    } else {
      return { tag, dryRun, repo, error: `unexpected argument ${arg}` };
    }
  }
  return { tag, dryRun, repo };
}

// Always returns 0: the release job logs failures and never fails an upload.
export function main(argv: string[] = process.argv.slice(2), deps: PrereleaseDeps = {}): number {
  const log = deps.log ?? console.log;
  try {
    const run = deps.run ?? defaultRun(deps);
    const parsed = parseArgs(argv, deps.env ?? process.env);
    if (parsed.error || !parsed.tag) {
      log(
        `usage: delete_shipped_prereleases.ts <released tag> [--dry-run] [--repo owner/name]` +
          (parsed.error ? ` (${parsed.error})` : ""),
      );
      return 0;
    }
    const releaseTag = parsed.tag;
    const released = commitOf(releaseTag, run);
    if (released === null) {
      log(`${releaseTag}: tag not found, nothing deleted`);
      return 0;
    }
    const tags = preReleases(parsed.repo, run, log);
    if (tags === null) return 0;
    if (tags.includes(releaseTag)) {
      log(`${releaseTag} is a pre-release, nothing deleted`);
      return 0;
    }
    for (const tag of [...tags].sort()) {
      const decision = classifyPrerelease(tag, parsed.repo, releaseTag, released, run, log);
      if (decision.action === "keep") {
        log(decision.why);
        continue;
      }
      if (parsed.dryRun) {
        log(`${decision.why}, would delete`);
        continue;
      }
      const result = run(["gh", "release", "delete", tag, "-R", parsed.repo, "--yes", "--cleanup-tag"]);
      if (result.status === 0) {
        log(`${decision.why}, deleted`);
      } else {
        log(`${tag}: deletion failed, skipped: ${result.stderr.trim()}`);
      }
    }
  } catch (error) {
    try {
      log(`delete_shipped_prereleases: ${error instanceof Error ? error.message : String(error)}`);
    } catch {
      // still exit 0
    }
  }
  return 0;
}
