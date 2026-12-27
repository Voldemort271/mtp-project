"""Build a historical training corpus from a small BugsInPy slice.

The BugsInPy/Python-specific pieces live in
:mod:`adapters.python_bugsinpy`; the generic orchestration (checkpoints,
parallel version tasks, pair-CSV schema) lives in :mod:`adapters.builder`.
This module keeps the historical import surface used by the other scripts.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.builder import build_corpus as _build_corpus_generic
from adapters.python_bugsinpy import (  # noqa: F401 (re-exported API)
    BUGS,
    BUGS_ROOT,
    CONFTEST_PATCH,
    CONFTEST_REPLACEMENT,
    GETARGSPEC_PATCH,
    GETARGSPEC_REPLACEMENT,
    HUNK_RE,
    TARGET_RE,
    WORK,
    BugsInPyAdapter,
    _PASSING_CAP,
    _STABLE_MAX_ATTEMPTS,
    _clean_sandbox_state,
    _collectable_subset,
    _mutable_lines,
    _operator_weights,
    _sample_mode,
    _stable_results,
    _stable_seed,
    _test_modules,
    fault_lines,
    make_sandbox,
    matches,
    prepare_checkout,
    read_info,
    select_tests,
    target_tests,
    version_pairs,
)

ADAPTER = BugsInPyAdapter()


def build_corpus(
    out_dir: Path = ROOT / "data",
    bugs: list[dict] | None = None,
    *,
    workers: int = 1,
) -> dict:
    return _build_corpus_generic(
        ADAPTER,
        out_dir=out_dir,
        bugs=bugs,
        workers=workers,
        root=ROOT,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "data",
        help="directory to write pairs.csv and fault_labels.csv",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="parallel workers for the mutant executions (0 = auto)",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="discard cached per-version checkpoints for the current sampling "
        "mode before building",
    )
    args = parser.parse_args()

    if args.fresh:
        cache = ADAPTER.work_dir / "_checkpoints" / ADAPTER.sampling_mode()
        existed = cache.exists()
        ADAPTER.clear_checkpoints()
        if existed:
            print(f"Cleared checkpoints: {cache}")

    workers = args.workers or min(os.cpu_count() or 4, 8)
    summary = build_corpus(out_dir=args.out, workers=workers)
    print(
        f"Wrote {summary['num_rows']} pair rows across "
        f"{summary['num_variants']} source versions and "
        f"{summary['num_faults']} known fault lines."
    )
    print(f"Pairs:  {summary['pairs_path']}")
    print(f"Faults: {summary['faults_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
