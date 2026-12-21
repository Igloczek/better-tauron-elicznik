// Docker access for the `scripts/verify --ci` legs. Limited to a server probe,
// a scoped pull, an image inspect and bounded `run --rm` mounts; never any
// daemon disk-usage accounting.
import { runCapture, whichCommand, type CaptureResult } from "./process.ts";

export type LogFn = (message: string) => void;
export type CaptureFn = (
  cmd: string[],
  options?: { cwd?: string; timeoutMs?: number },
) => CaptureResult;

export type DockerDeps = {
  env?: Record<string, string | undefined>;
  log?: LogFn;
  capture?: CaptureFn;
  which?: (name: string) => string | null;
};

// The docker binary, with the current image pulled; null when it cannot run,
// after saying why. An unchanged image pulls in a second or two; a failed pull
// falls back to a cached copy with a warning, and no copy at all is a skip.
export function dockerImage(image: string, deps: DockerDeps = {}): string | null {
  const env = deps.env ?? process.env;
  const log = deps.log ?? console.log;
  const capture = deps.capture ?? runCapture;
  const docker = (deps.which ?? ((name: string) => whichCommand(name, env)))("docker");
  if (docker === null) return null;
  try {
    const probe = capture([docker, "version", "-f", "{{.Server.Version}}"], { timeoutMs: 30_000 });
    if (probe.status !== 0) {
      log("verify: the Docker daemon is not reachable");
      return null;
    }
    const pulled = capture([docker, "pull", "-q", image], { timeoutMs: 600_000 });
    if (pulled.status !== 0) {
      const cached = capture([docker, "image", "inspect", image]);
      if (cached.status !== 0) {
        log(`verify: cannot pull ${image}`);
        return null;
      }
      log(`verify: cannot pull ${image}; using the cached copy, which CI may have moved past`);
    }
  } catch {
    log(`verify: cannot pull ${image}`);
    return null;
  }
  return docker;
}
