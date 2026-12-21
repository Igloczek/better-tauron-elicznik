// Tests for scripts/guard: diff parsing, changed-line coverage, ranges, and
// fail-closed behaviour when the check cannot run.
import { afterEach, describe, expect, test } from "bun:test";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  CannotRun,
  CANNOT_RUN,
  changedLines,
  INTEGRATION,
  main,
  ranges,
  REAL_PATH_TESTS,
  uncovered,
} from "../../scripts/lib/guard.ts";

const MODULE = INTEGRATION + "coordinator.py";

const DIFF = `\
diff --git a/${MODULE} b/${MODULE}
index 1111111..2222222 100644
--- a/${MODULE}
+++ b/${MODULE}
@@ -10,0 +11,3 @@ class Coordinator:
+    a
+    b
+    c
@@ -40 +43 @@ def x():
-    old
+    new
@@ -60,2 +63,0 @@ def y():
-    gone
-    gone
diff --git a/${INTEGRATION}removed.py b/${INTEGRATION}removed.py
deleted file mode 100644
--- a/${INTEGRATION}removed.py
+++ /dev/null
@@ -1,2 +0,0 @@
-x = 1
-y = 2
`;

const temps: string[] = [];

function makeRoot(withRealPathTests = false): string {
  const root = mkdtempSync(join(tmpdir(), "tauron-guard-test-"));
  temps.push(root);
  if (withRealPathTests) {
    for (const test of REAL_PATH_TESTS) {
      const target = join(root, test);
      mkdirSync(join(target, ".."), { recursive: true });
      writeFileSync(target, "");
    }
  }
  return root;
}

afterEach(() => {
  for (const dir of temps.splice(0)) rmSync(dir, { recursive: true, force: true });
});

test("the real-path list is the agreed end-to-end suite", () => {
  expect(REAL_PATH_TESTS).toEqual([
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
  ]);
});

describe("changedLines", () => {
  test("are the added lines of the new file; pure deletions and deleted files add nothing", () => {
    const result = changedLines(DIFF);
    expect([...(result.get(MODULE) ?? [])].sort((a, b) => a - b)).toEqual([11, 12, 13, 43]);
    expect(result.has(INTEGRATION + "removed.py")).toBe(false);
  });

  test("an empty diff changes nothing", () => {
    expect(changedLines("").size).toBe(0);
  });
});

describe("uncovered", () => {
  test("only changed lines no test ran are uncovered; a never-measured file loses every line", () => {
    const changes = new Map<string, Set<number>>([
      [MODULE, new Set([11, 12, 13, 43])],
      [INTEGRATION + "never_imported.py", new Set([1, 2])],
    ]);
    const coverage = { files: { [MODULE]: { executed_lines: [11, 13], missing_lines: [12, 43, 99] } } };
    const result = uncovered(changes, coverage, "/repo");
    expect(result.get(MODULE)).toEqual([12, 43]);
    expect(result.get(INTEGRATION + "never_imported.py")).toEqual([1, 2]);
  });

  test("absolute coverage paths match the diff", () => {
    const root = makeRoot();
    const changes = new Map([[MODULE, new Set([5])]]);
    const coverage = { files: { [join(root, MODULE)]: { executed_lines: [5], missing_lines: [] } } };
    expect(uncovered(changes, coverage, root).size).toBe(0);
  });
});

describe("ranges", () => {
  test("compresses consecutive runs", () => {
    expect(ranges([1, 2, 3, 7, 9, 10])).toBe("1-3, 7, 9-10");
    expect(ranges([4])).toBe("4");
    expect(ranges([])).toBe("");
  });
});

describe("main: fail closed and pass/fail paths", () => {
  test("missing real-path tests cannot run (exit 2, nothing runs)", async () => {
    const root = makeRoot();
    const ran: string[][] = [];
    const code = await main([], {
      root,
      log: () => {},
      run: async (cmd) => {
        ran.push(cmd);
        return 0;
      },
      getChanges: () => new Map(),
    });
    expect(code).toBe(CANNOT_RUN);
    expect(ran).toEqual([]);
  });

  test("a missing base cannot run (exit 2, nothing runs)", async () => {
    const root = makeRoot(true);
    const ran: string[][] = [];
    const code = await main(["no-such-ref-for-the-guard"], {
      root,
      log: () => {},
      run: async (cmd) => {
        ran.push(cmd);
        return 0;
      },
      getChanges: () => {
        throw new CannotRun("git merge-base failed");
      },
    });
    expect(code).toBe(CANNOT_RUN);
    expect(ran).toEqual([]);
  });

  test("a real-path failure fails the guard", async () => {
    const root = makeRoot(true);
    const code = await main([], {
      root,
      log: () => {},
      run: async () => 1,
      getChanges: () => new Map(),
    });
    expect(code).toBe(1);
  });

  test("no integration changes pass after the real-path tests", async () => {
    const root = makeRoot(true);
    const ran: string[][] = [];
    const code = await main([], {
      root,
      log: () => {},
      run: async (cmd) => {
        ran.push(cmd);
        return 0;
      },
      getChanges: () => new Map(),
    });
    expect(code).toBe(0);
    expect(ran).toHaveLength(1);
    expect(ran[0]).toContain("tests/test_config_flow.py");
  });

  function coverageRunner(missing: number[]) {
    return async (cmd: string[]): Promise<number> => {
      const joined = cmd.join(" ");
      const match = /--cov-report=json:(\S+)/.exec(joined);
      if (match) {
        writeFileSync(match[1] as string, JSON.stringify({ files: { [MODULE]: { missing_lines: missing } } }));
      }
      return 0;
    };
  }

  test("uncovered changed lines fail with their ranges", async () => {
    const root = makeRoot(true);
    const logs: string[] = [];
    const code = await main([], {
      root,
      log: (m) => logs.push(m),
      run: coverageRunner([12, 13]),
      getChanges: () => new Map([[MODULE, new Set([11, 12, 13])]]),
    });
    expect(code).toBe(1);
    expect(logs.join("\n")).toContain(`${MODULE}: 12-13`);
  });

  test("covered changed lines pass", async () => {
    const root = makeRoot(true);
    const code = await main([], {
      root,
      log: () => {},
      run: coverageRunner([]),
      getChanges: () => new Map([[MODULE, new Set([11])]]),
    });
    expect(code).toBe(0);
  });

  test("a missing coverage report cannot run (exit 2)", async () => {
    const root = makeRoot(true);
    const code = await main([], {
      root,
      log: () => {},
      run: async () => 0,
      getChanges: () => new Map([[MODULE, new Set([11])]]),
    });
    expect(code).toBe(CANNOT_RUN);
  });
});
