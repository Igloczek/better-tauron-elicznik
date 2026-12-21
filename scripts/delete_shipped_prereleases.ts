#!/usr/bin/env bun
// Delete the pre-releases a stable release has shipped (release and tag).
// Logic in scripts/lib/prereleases.ts; always exits 0. Usage:
//   bun scripts/delete_shipped_prereleases.ts <released tag> [--dry-run] [--repo owner/name]
import { main } from "./lib/prereleases.ts";

if (import.meta.main) {
  process.exit(main(Bun.argv.slice(2)));
}
