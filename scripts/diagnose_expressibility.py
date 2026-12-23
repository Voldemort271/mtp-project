"""Measure the TRUE expressibility ceiling of each non-expressible bug.

For every bug, exhaustively mutate the fault *line(s)* (no sampling budget) and
execute each fault-line mutant against the bug's failing tests. A bug is truly
expressible if at least one fault-line mutant flips a failing test's outcome —
this separates the "sampling gap" (deep fault lines never mutated under the
300-mutant cap) from the "operator gap" (mutated but no flip).

This is a diagnostic: it does NOT feed back into the corpus or model features.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from execution.pytest_runner import run_pytest
from mutation_engine.generator import generate_mutants
from scripts.build_bugs import (
    BUGS,
    BUGS_ROOT,
    WORK,
    fault_lines,
    make_sandbox,
    select_tests,
)

def _diagnose(spec: dict) -> dict:
    project, bug = spec["project"], spec["bug"]
    variant_id = f"{project}-{bug}"
    python = WORK / spec["venv"] / "venv" / "bin" / "python"
    bug_dir = BUGS_ROOT / project / "bugs" / str(bug)
    checkout = WORK / f"{project}_{bug}" / project
    sandbox = make_sandbox(checkout, f"{project}_{bug}_exprdiag", project)
    tests, failing = select_tests(sandbox, bug_dir, python)
    faults = fault_lines((bug_dir / "bug_patch.txt").read_text())

    if not failing:
        return {"variant": variant_id, "status": "no-failing-tests",
                "n_fault_mutants": 0, "flip": False}

    # Execute only failing tests to keep the diagnostic cheap.
    baseline = run_pytest(sandbox, list(failing), python)

    total_mutants = 0
    flipped = False
    flip_detail = ""
    for relative_file, lines in faults.items():
        path = sandbox / relative_file
        if not path.exists():
            continue
        original = path.read_text()
        fault_mutants = generate_mutants(original, limit=None, only_lines=set(lines))
        for mutant in fault_mutants:
            total_mutants += 1
            path.write_text(mutant["source"])
            try:
                results = run_pytest(sandbox, list(failing), python)
            finally:
                path.write_text(original)
            for test_id in failing:
                if results.get(test_id, "fail") != baseline.get(test_id, "fail"):
                    flipped = True
                    flip_detail = (
                        f"{relative_file}:{mutant['line']} "
                        f"{mutant['mutation_type']}/{mutant['detail']}"
                    )
                    break
            if flipped:
                break
        if flipped:
            break

    return {
        "variant": variant_id,
        "status": "expressible" if flipped else "inexpressible",
        "n_fault_mutants": total_mutants,
        "flip": flipped,
        "flip_detail": flip_detail,
    }


def _corpus_expressibility() -> tuple[set[str], set[str]]:
    """Return (expressible variants, all variants) from the built corpus."""
    from scripts._common import is_expressible

    pairs = pd.read_csv(ROOT / "data" / "pairs.csv")
    faults = pd.read_csv(ROOT / "data" / "fault_labels.csv")
    expressible: set[str] = set()
    all_bugs: set[str] = set()
    for variant_id, group in faults.groupby("source_version"):
        variant_id = str(variant_id)
        all_bugs.add(variant_id)
        lines = [
            (str(f), int(line))
            for f, line in zip(group["file"], group["fault_line"])
        ]
        variant = pairs[pairs["source_version"] == variant_id]
        if is_expressible(variant, lines):
            expressible.add(variant_id)
    return expressible, all_bugs


def main() -> int:
    from concurrent.futures import ProcessPoolExecutor

    expressible, all_bugs = _corpus_expressibility()
    non_expressible = all_bugs - expressible
    bugs = [s for s in BUGS if f"{s['project']}-{s['bug']}" in non_expressible]
    print(f"Diagnosing {len(bugs)} non-expressible bugs (exhaustive fault-line mutation)...",
          flush=True)

    with ProcessPoolExecutor(max_workers=6) as executor:
        futures = [executor.submit(_diagnose, spec) for spec in bugs]
        results = []
        for i, future in enumerate(futures, 1):
            r = future.result()
            results.append(r)
            print(
                f"[{i}/{len(bugs)}] {r['variant']:12s} -> {r['status']:14s} "
                f"({r['n_fault_mutants']} fault-line mutants)"
                + (f"  via {r['flip_detail']}" if r["flip"] else ""),
                flush=True,
            )

    df = pd.DataFrame(results)
    print("\n=== Summary ===")
    print(df[["variant", "status", "n_fault_mutants"]].to_string(index=False))
    expr = df[df.status == "expressible"]
    print(f"\nTrue expressibility: {len(expr)}/{len(bugs)} of the previously "
          f"non-expressible bugs are expressible under exhaustive fault-line mutation.")
    print(f"Combined with the {len(expressible)} expressible bugs, ceiling = "
          f"{len(expressible) + len(expr)}/{len(all_bugs)} bugs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
