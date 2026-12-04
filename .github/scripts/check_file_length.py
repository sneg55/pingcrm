#!/usr/bin/env python3
import argparse
import subprocess
import sys
from pathlib import Path

MAX_LINES = 300
ROOTS = ("backend/app", "backend/mcp_server", "frontend/src", "chrome-extension", "whatsapp-sidecar/src")
SUFFIXES = (".py", ".ts", ".tsx", ".js", ".mjs")
EXCLUDED_MARKERS = (".test.", "/test/", "/tests/", "__mocks__", ".d.ts")
BASELINE_PATH = Path(".github/scripts/file-length-baseline.txt")


def tracked_source_files() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "--", *ROOTS], check=True, capture_output=True, text=True
    ).stdout.splitlines()
    return [
        path
        for path in listed
        if path.endswith(SUFFIXES) and not any(marker in path for marker in EXCLUDED_MARKERS)
    ]


def line_count(path: str) -> int:
    with open(path, encoding="utf-8", errors="replace") as handle:
        return sum(1 for _ in handle)


def read_baseline() -> dict[str, int]:
    if not BASELINE_PATH.exists():
        return {}
    entries = {}
    for row in BASELINE_PATH.read_text().splitlines():
        if row.strip():
            count, path = row.split(maxsplit=1)
            entries[path] = int(count)
    return entries


def all_counts() -> dict[str, int]:
    return {path: line_count(path) for path in tracked_source_files() if Path(path).exists()}


def oversized() -> dict[str, int]:
    return {path: count for path, count in all_counts().items() if count > MAX_LINES}


def write_baseline() -> None:
    rows = sorted(oversized().items(), key=lambda item: (-item[1], item[0]))
    BASELINE_PATH.write_text("".join(f"{count} {path}\n" for path, count in rows))
    print(f"Wrote {len(rows)} entries to {BASELINE_PATH}")


def check() -> int:
    baseline = read_baseline()
    counts = all_counts()
    current = {path: count for path, count in counts.items() if count > MAX_LINES}
    new_files = sorted(path for path in current if path not in baseline)
    grown = sorted(path for path in current if path in baseline and current[path] > baseline[path])
    shrunk = sorted(path for path in baseline if counts.get(path, 0) < baseline[path])

    for path in new_files:
        print(f"ERROR: {path} has {current[path]} lines (limit {MAX_LINES}). Split it by concern.")
    for path in grown:
        print(f"ERROR: {path} grew from {baseline[path]} to {current[path]} lines. It is already over {MAX_LINES}; split it instead of adding to it.")
    for path in shrunk:
        print(f"NOTE: {path} is now {counts.get(path, 0)} lines (baseline {baseline[path]}). Run with --update to lower the baseline.")

    print(f"{len(current)} files over {MAX_LINES} lines, {len(baseline)} in baseline.")
    return 1 if new_files or grown else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--update", action="store_true")
    if parser.parse_args().update:
        write_baseline()
        return 0
    return check()


if __name__ == "__main__":
    sys.exit(main())
