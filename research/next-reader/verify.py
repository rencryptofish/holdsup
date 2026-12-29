"""Verify both prompt studies, checked readings and explorer offline without writing scores."""

from __future__ import annotations

import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE = Path(__file__).resolve().parent
REPO = BASE.parents[1]


def verify_inputs():
    from authoring import build
    from final_selection import select
    from frozen.verify import verify
    from reader_study import pools, read
    from select_reader import choose

    verify()
    if choose() != read(BASE / "selection.json") or select() != read(
        BASE / "final-selection.json"
    ):
        raise ValueError("selection changed")
    first = build([BASE / "transfer" / f"author{i}.json" for i in range(1, 7)])
    if first != pools("transfer")["transfer"]:
        raise ValueError("first transfer suite changed")


def jobs():
    audit = BASE.parent / "path-audit"
    yield audit / "path_audit.py", "--check"
    yield audit / "raw_scores.py", "--archive", audit / "gpt-6.3", "--check"
    for script in (
        "prospective/assemble",
        "validation/assemble",
        "explore",
        "last_comparison",
        "suggestions",
        "replication/compare",
        "checked_failures",
        "wording/judge",
        "transfer-diagnosis/paths/replay",
        "transfer-diagnosis/wording/wording_replay",
        "meaning/replay",
        "validation-diagnosis/agreement/agreement",
        "validation-diagnosis/metadata/replay",
        "rollup",
        "triage",
        "route_rules",
    ):
        yield BASE / f"{script}.py", "--check"
    yield (BASE / "routing" / "verify.py",)
    yield BASE / "suggestions.py", "--prospective", "--check"
    for name in (
        "evidence",
        "trace",
        "dependencies",
        "focused",
        "scope",
        "grounded",
        "transfer/roles",
        "transfer/focused",
        "transfer/scope",
        "transfer/grounded",
        "validation/roles",
        "validation/grounded",
        "prospective/roles",
        "routing/grounded",
    ):
        yield BASE / "reader_study.py", "check", BASE / name
    for group in ("known", "transfer", "validation", "prospective"):
        yield BASE / "checked_study.py", "check", group
    for group in ("validation", "prospective"):
        yield BASE / "ablate.py", "check", group
    yield BASE / "blend_study.py", "check", "known"


def run(job):
    # Separate interpreters keep historical modules with shared filenames isolated.
    command = [sys.executable, "-B", *job]
    result = subprocess.run(command, cwd=REPO, capture_output=True, text=True)
    name = " ".join(str(k.relative_to(REPO) if isinstance(k, Path) else k) for k in job)
    if result.returncode:
        raise RuntimeError(f"{name}\n{result.stdout}\n{result.stderr}")
    return name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=2, help="concurrent local replays")
    args = parser.parse_args()
    if args.jobs < 1 or not __debug__:
        parser.error("Use at least one worker and enable Python assertions.")
    verify_inputs()
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        pending = [pool.submit(run, job) for job in jobs()]
        for n, item in enumerate(as_completed(pending), 1):
            print(f"[{n}/{len(pending)}] {item.result()}", flush=True)
    print("All local replays matched.")


if __name__ == "__main__":
    main()
