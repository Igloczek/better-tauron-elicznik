// The HACS leg of `scripts/verify --ci`: the check runs inside the HACS action's
// own image (ghcr.io/hacs/action:main), with the schemas HACS ships. The Python
// source lives here as a string and is written to a temp file at run time, so
// no standalone .py check script is committed to the repository.
import { dockerImage, type DockerDeps } from "./docker.ts";
import { runInherited, type InheritedRunner } from "./process.ts";

export const HACS_IMAGE =
  "ghcr.io/hacs/action:main@sha256:cd00fe11ceb74bd469c8511c32d37020c6bb42542d42d37a75be0878c28912a1"; // what hacs/action@main runs, digest-pinned

// Offline equivalent of the HACS action's file checks: hacs.json schema,
// zip_release/filename, exactly one integration manifest schema (and the
// categories schema when present), a shipped brand icon, and a README image.
// The action's GitHub-metadata checks still run in CI.
export const HACS_CHECK_PY = `"""Offline HACS file checks, run inside the HACS action image."""
from __future__ import annotations
import json
from pathlib import Path
import sys
from custom_components.hacs.utils.validate import (  # type: ignore[import-not-found]
    HACS_MANIFEST_JSON_SCHEMA,
    INTEGRATION_MANIFEST_CATEGORIES_SCHEMA,
    INTEGRATION_MANIFEST_JSON_SCHEMA,
)
from voluptuous import Invalid  # type: ignore[import-not-found]
from voluptuous.humanize import humanize_error  # type: ignore[import-not-found]

def check(root):
    errors = []
    def validate(name, schema, data):
        try:
            schema(data)
        except Invalid as exception:
            errors.append(name + ": " + humanize_error(data, exception))
    hacs_json = root / "hacs.json"
    if not hacs_json.is_file():
        return ["the repository has no 'hacs.json' file"]
    hacs = json.loads(hacs_json.read_text(encoding="utf-8"))
    validate("hacs.json", HACS_MANIFEST_JSON_SCHEMA, hacs)
    if hacs.get("zip_release") and not hacs.get("filename"):
        errors.append("hacs.json: zip_release is true, but filename is not set")
    manifests = sorted((root / "custom_components").glob("*/manifest.json"))
    if len(manifests) != 1:
        return [*errors, "expected one custom_components/<domain>/manifest.json, found " + str(len(manifests))]
    manifest_path = manifests[0]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validate("manifest.json", INTEGRATION_MANIFEST_JSON_SCHEMA, manifest)
    if "categories" in manifest:
        validate("manifest.json categories", INTEGRATION_MANIFEST_CATEGORIES_SCHEMA, manifest)
    if not (manifest_path.parent / "brand" / "icon.png").is_file():
        errors.append("no brand icon at " + str(manifest_path.parent.relative_to(root)) + "/brand/icon.png")
    readme = next((p for p in root.iterdir() if p.name.lower() in ("readme", "readme.md")), None)
    if readme is None:
        errors.append("the repository has no information file (README.md)")
    elif not any("<img" in line or "![" in line for line in readme.read_text(encoding="utf-8").splitlines()):
        errors.append("the README has no images")
    return errors

def main():
    errors = check(Path(sys.argv[1]))
    for error in errors:
        print("HACS: " + error)
    print("HACS: local checks " + ("FAILED" if errors else "passed"))
    return 1 if errors else 0

if __name__ == "__main__":
    sys.exit(main())
`;

export function hacsCommand(docker: string, root: string, checkFile: string, image: string = HACS_IMAGE): string[] {
  return [
    docker,
    "run",
    "--rm",
    "-v",
    `${root}:/repo:ro`,
    "-v",
    `${checkFile}:/check.py:ro`,
    "-e",
    "PYTHONPATH=/hacs",
    "--entrypoint",
    "python3",
    "-w",
    "/hacs",
    image,
    "/check.py",
    "/repo",
  ];
}

export type HacsLegDeps = DockerDeps & {
  run?: InheritedRunner;
  writeCheckFile?: () => { path: string; cleanup: () => void };
};

export function hacsLegSkipReason(image: string = HACS_IMAGE): string {
  return `Docker cannot run ${image}`;
}

// Runs the check inside the HACS image with an inline temp Python file.
// Returns a number (the check's exit status) or a string skip reason.
export async function runHacsLeg(root: string, deps: HacsLegDeps = {}): Promise<number | string> {
  const docker = dockerImage(HACS_IMAGE, deps);
  if (docker === null) return hacsLegSkipReason();
  const run = deps.run ?? runInherited;
  let written: { path: string; cleanup: () => void } | undefined;
  if (deps.writeCheckFile) {
    written = deps.writeCheckFile();
  } else {
    const { mkdtempSync, rmSync, writeFileSync } = await import("node:fs");
    const { tmpdir } = await import("node:os");
    const { join } = await import("node:path");
    const dir = mkdtempSync(join(tmpdir(), "hacs-check-"));
    const path = join(dir, "check.py");
    writeFileSync(path, HACS_CHECK_PY, "utf8");
    written = { path, cleanup: () => rmSync(dir, { recursive: true, force: true }) };
  }
  try {
    return await run(hacsCommand(docker, root, written.path), { cwd: root });
  } finally {
    written.cleanup();
  }
}
