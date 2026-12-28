"""Build a small Java/Defects4J spike corpus with the generic adapter builder.

Requires the selective local toolchain described in ``docs/JAVA_SPIKE.md``
(JDK 11, Major, Defects4J framework, Perl modules) and network access for the
first checkout of each project repository.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.builder import build_corpus
from adapters.java_defects4j import JavaDefects4JAdapter


def _parse_bugs(raw: str) -> list[dict]:
    specs = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        project, _, bug = item.partition("-")
        if not bug:
            raise SystemExit(f"Invalid bug spec {item!r}; expected e.g. Lang-1")
        specs.append({"project": project, "bug": int(bug)})
    if not specs:
        raise SystemExit("No bugs specified")
    return specs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bugs",
        default="Lang-1",
        help="comma-separated Project-Bug list (e.g. Lang-1,Lang-27)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "artifacts" / "java_spike",
        help="output directory for pairs.csv and fault_labels.csv",
    )
    parser.add_argument("--pass-cap", type=int, default=6)
    parser.add_argument("--max-mutants", type=int, default=300)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument(
        "--keep-workspace",
        action="store_true",
        help="keep sandboxes/checkouts after a successful build (normally auto-cleaned)",
    )
    args = parser.parse_args()

    adapter = JavaDefects4JAdapter(
        _parse_bugs(args.bugs),
        pass_cap=args.pass_cap,
        max_mutants=args.max_mutants,
    )
    summary = build_corpus(
        adapter, args.out, workers=args.workers, root=ROOT
    )
    if not args.keep_workspace:
        adapter.cleanup_temp_workspace()
    print(
        f"Wrote {summary['num_rows']} pair rows across "
        f"{summary['num_variants']} source versions and "
        f"{summary['num_faults']} known fault lines."
    )
    print(f"Pairs:  {summary['pairs_path']}")
    print(f"Faults: {summary['faults_path']}")
    if summary.get("coverage_path"):
        print(f"Coverage: {summary['coverage_path']}")
    pairs = pd.read_csv(summary["pairs_path"])
    if len(pairs):
        print(
            "outcome_changed by version/baseline: "
            + pairs.groupby(
                ["source_version", "baseline_test_result", "outcome_changed"]
            ).size().to_string()
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
