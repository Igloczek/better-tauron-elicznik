// Requirements composition and PyPI freshness for the two Home Assistant legs.
import { readFileSync } from "node:fs";
import { join } from "node:path";

export const HARNESS = "pytest-homeassistant";
export const HARNESS_PIN = `${HARNESS}==`;
export const PYPI_URL = (packageName: string) => `https://pypi.org/pypi/${packageName}/json`;
export const STABLE = /^\d+\.\d+\.\d+$/;

export type HaLeg = "latest" | "minimum";
export type LogFn = (message: string) => void;
export type FetchLike = (url: string) => Promise<{
  ok?: boolean;
  status?: number;
  json(): Promise<unknown>;
}>;

// The test requirements as CI's "Install dependencies" step puts them together:
// latest is requirements_test.txt as-is; minimum drops the pytest-homeassistant==
// line and appends requirements_test_min.txt.
export function composeRequirements(latest: string, minimum: string, leg: HaLeg): string {
  if (leg === "latest") return latest;
  const lines = latest.split(/(?<=\n)/).filter((line) => !line.startsWith(HARNESS_PIN));
  return lines.join("") + minimum;
}

export function requirementsForLeg(root: string, leg: HaLeg): string {
  const latest = readFileSync(join(root, "requirements_test.txt"), "utf8");
  if (leg === "latest") return latest;
  const minimum = readFileSync(join(root, "requirements_test_min.txt"), "utf8");
  return composeRequirements(latest, minimum, leg);
}

export function harnessPins(requirementsText: string): string[] {
  return requirementsText
    .split("\n")
    .filter((line) => line.startsWith(HARNESS_PIN))
    .map((line) => line.slice(HARNESS_PIN.length).split("#")[0]?.trim() ?? "");
}

export type PypiReleaseFile = { yanked?: boolean };

export function newestStableFromReleases(releases: Record<string, PypiReleaseFile[]>): string {
  const stable = Object.entries(releases)
    .filter(([version, files]) => STABLE.test(version) && files.some((file) => !file.yanked))
    .map(([version]) => version);
  if (stable.length === 0) throw new Error("no stable release on PyPI");
  stable.sort((a, b) => {
    const pa = a.split(".").map(Number);
    const pb = b.split(".").map(Number);
    return (pa[0] ?? 0) - (pb[0] ?? 0) || (pa[1] ?? 0) - (pb[1] ?? 0) || (pa[2] ?? 0) - (pb[2] ?? 0);
  });
  return stable[stable.length - 1] as string;
}

const defaultFetch: FetchLike = (url) => fetch(url) as unknown as ReturnType<FetchLike>;

export async function newestStable(packageName: string, fetchFn: FetchLike = defaultFetch): Promise<string> {
  const response = await fetchFn(PYPI_URL(packageName));
  if (response.ok === false) throw new Error(`HTTP ${response.status ?? "error"}`);
  const data = (await response.json()) as { releases?: Record<string, PypiReleaseFile[]> };
  if (!data.releases) throw new Error("PyPI answer has no releases");
  return newestStableFromReleases(data.releases);
}

export function releaseMonth(version: string): [number, number] {
  const [year, month] = version.split(".");
  return [Number(year), Number(month)];
}

// 0 when requirements_test.txt pins the newest stable monthly release; 1 when it
// is a month behind (a newer patch release only warns; Dependabot bumps it). A
// string result is a skip reason: PyPI could not be read, so the run is
// INCOMPLETE (exit 2), never green.
export async function latestPinIsNewest(
  root: string,
  fetchFn: FetchLike = defaultFetch,
  log: LogFn = console.log,
): Promise<number | string> {
  let pins: string[] = [];
  try {
    pins = harnessPins(readFileSync(join(root, "requirements_test.txt"), "utf8"));
  } catch {
    pins = [];
  }
  if (pins.length !== 1 || !STABLE.test(pins[0] ?? "")) {
    log(`verify: requirements_test.txt must pin one stable ${HARNESS} release`);
    return 1;
  }
  const pinned = pins[0] as string;
  let newest: string;
  try {
    newest = await newestStable(HARNESS, fetchFn);
  } catch (error) {
    return `cannot read the newest stable Home Assistant from PyPI: ${error instanceof Error ? error.message : String(error)}`;
  }
  if (pinned === newest) {
    log(`verify: the latest leg ran the newest stable Home Assistant, ${newest}`);
    return 0;
  }
  const bump = `pin ${HARNESS_PIN}${newest} in requirements_test.txt`;
  const [pinnedYear, pinnedMonth] = releaseMonth(pinned);
  const [newestYear, newestMonth] = releaseMonth(newest);
  if (pinnedYear < newestYear || (pinnedYear === newestYear && pinnedMonth < newestMonth)) {
    log(`verify: the latest leg ran Home Assistant ${pinned}, but ${newest} is out: ${bump}`);
    return 1;
  }
  log(`verify: warning: Home Assistant ${newest} is out, the latest leg ran ${pinned}: ${bump}`);
  return 0;
}
