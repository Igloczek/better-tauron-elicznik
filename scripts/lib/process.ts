// Shared subprocess helpers for the Bun/TS scripts (built-ins only).
import { spawn, spawnSync } from "node:child_process";
import { existsSync, statSync } from "node:fs";
import { delimiter, join } from "node:path";

export type RunnerOptions = {
  cwd?: string;
  env?: Record<string, string | undefined>;
  timeoutMs?: number;
};

export type CaptureResult = { status: number; stdout: string; stderr: string };

const SIGNAL_NUMBERS: Record<string, number> = {
  SIGHUP: 1,
  SIGINT: 2,
  SIGQUIT: 3,
  SIGABRT: 6,
  SIGKILL: 9,
  SIGTERM: 15,
};

export function shellJoin(cmd: string[]): string {
  return cmd
    .map((part) => (/[^A-Za-z0-9_@%+=:,./-]/.test(part) ? `'${part.replaceAll("'", "'\\''")}'` : part))
    .join(" ");
}

export function whichCommand(name: string, env: Record<string, string | undefined> = process.env): string | null {
  if (name.includes("/")) {
    try {
      return existsSync(name) && statSync(name).isFile() ? name : null;
    } catch {
      return null;
    }
  }
  for (const dir of (env.PATH ?? "").split(delimiter)) {
    if (!dir) continue;
    const candidate = join(dir, name);
    try {
      if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
    } catch {
      // keep searching
    }
  }
  return null;
}

export function runCapture(cmd: string[], options: RunnerOptions = {}): CaptureResult {
  const result = spawnSync(cmd[0] as string, cmd.slice(1), {
    cwd: options.cwd,
    env: { ...process.env, ...options.env },
    encoding: "utf8",
    timeout: options.timeoutMs,
  });
  return {
    status: result.status ?? 1,
    stdout: result.stdout ?? "",
    stderr: result.stderr ?? (result.error ? String(result.error) : ""),
  };
}

export type InheritedRunner = (cmd: string[], options?: RunnerOptions) => Promise<number>;

// Run a tool in the foreground, forwarding termination signals to it and waiting
// for it, so cleanup in this process (private temp dirs) still runs. The child
// stays in our process group, so a group kill from a terminal/outer timeout
// reaches it too.
export const runInherited: InheritedRunner = (cmd, options = {}) =>
  new Promise((resolve) => {
    console.log(`+ ${shellJoin(cmd)}`);
    const child = spawn(cmd[0] as string, cmd.slice(1), {
      cwd: options.cwd,
      env: { ...process.env, ...options.env },
      stdio: "inherit",
    });
    const signals: NodeJS.Signals[] = ["SIGINT", "SIGTERM", "SIGHUP"];
    const forward = (signal: NodeJS.Signals) => {
      try {
        child.kill(signal);
      } catch {
        // child already gone
      }
    };
    const handlers = new Map<NodeJS.Signals, () => void>();
    for (const signal of signals) {
      const handler = () => forward(signal);
      handlers.set(signal, handler);
      process.on(signal, handler);
    }
    const cleanup = () => {
      for (const [signal, handler] of handlers) process.off(signal, handler);
    };
    child.on("error", (error) => {
      cleanup();
      console.error(`failed to run ${cmd[0]}: ${String(error)}`);
      resolve(127);
    });
    child.on("exit", (code, signal) => {
      cleanup();
      if (signal) resolve(128 + (SIGNAL_NUMBERS[signal] ?? 1));
      else resolve(code ?? 1);
    });
  });
