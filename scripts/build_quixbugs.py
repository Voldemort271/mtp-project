"""Build a QuixBugs corpus in the same pairs.csv / fault_labels.csv format.

QuixBugs programs are tiny, single-function, single-line-bug Python programs
with JSON test cases. This runs each mutant in-process (with a per-test timeout
because some buggy programs loop forever) and records per-test outcome changes
and coverage, matching the BugsInPy corpus schema.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import importlib
import json
import pickle
import shutil
import signal
import sys
import warnings
from pathlib import Path

import coverage
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from features.extractor import node_metadata
from mutation_engine.generator import generate_mutants

QUIX = ROOT / "benchmarks" / "QuixBugs"
SANDBOX = ROOT / "benchmarks" / "work" / "_quixbugs_build"
TEST_TIMEOUT = 0.2
MUTANT_CAP = 200
PROGRAM_TIMEOUT = 90
SKIP_PROGRAMS = {"levenshtein", "longest_common_subsequence"}


class _Timeout(Exception):
    pass


def _alarm(signum, frame):  # noqa: ARG001
    raise _Timeout()


signal.signal(signal.SIGALRM, _alarm)


def _purge() -> None:
    for mod in [m for m in sys.modules
                if m == "python_programs" or m.startswith("python_programs.")]:
        del sys.modules[mod]


def _load_cases(prog: str) -> list | None:
    path = SANDBOX / "json_testcases" / f"{prog}.json"
    if not path.exists():
        return None
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _changed_lines(buggy: str, correct: str) -> list[int]:
    a, b = buggy.splitlines(), correct.splitlines()
    lines: set[int] = set()
    for tag, i1, i2, _j1, _j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if tag in ("replace", "delete"):
            lines.update(range(i1 + 1, i2 + 1))
    # Drop docstring lines (buggy files carry a trailing module docstring).
    doc: set[int] = set()
    for node in ast.walk(ast.parse(buggy)):
        if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            doc.update(range(node.lineno, node.end_lineno + 1))
    return sorted(lines - doc)


def _run_source(prog: str, source: str, cases: list, path: Path):
    path.write_text(source)
    _purge()
    mod = importlib.import_module(f"python_programs.{prog}")
    func = getattr(mod, prog)
    fname = str(path)
    results: dict[str, str] = {}
    cov = coverage.Coverage(data_file=None, include=[fname])
    cov.start()
    try:
        for i, (input_data, expected) in enumerate(cases):
            tid = f"test_{i}"
            cov.switch_context(tid)
            signal.setitimer(signal.ITIMER_REAL, TEST_TIMEOUT)
            timed_out = False
            try:
                result = func(*input_data)
                ok = result == expected
            except _Timeout:
                ok = False
                timed_out = True
            except Exception:
                ok = False
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
            results[tid] = "pass" if ok else "fail"
            if timed_out:
                # A hanging program will hang on most inputs; stop early and
                # mark the remainder as failures instead of paying the timeout
                # for every case.
                for j in range(i + 1, len(cases)):
                    results[f"test_{j}"] = "fail"
                break
    finally:
        cov.stop()
    covered: dict[str, set[int]] = {tid: set() for tid in results}
    data = cov.get_data()
    for filename in data.measured_files():
        if filename == fname:
            for line, contexts in data.contexts_by_lineno(filename).items():
                for ctx in contexts:
                    if ctx in covered:
                        covered[ctx].add(line)
    return results, covered


def build_program(prog: str) -> tuple[list[dict], list[dict]]:
    buggy_path = SANDBOX / "python_programs" / f"{prog}.py"
    correct_path = SANDBOX / "correct_python_programs" / f"{prog}.py"
    original = buggy_path.read_text()
    buggy = original
    correct = correct_path.read_text()
    cases = _load_cases(prog)
    if cases is None:
        return [], []  # Node-based tests (graph/linked-list) not handled here
    fault_lines = _changed_lines(buggy, correct)

    rows: list[dict] = []
    fault_rows: list[dict] = []
    try:
        for version, source, is_fixed in (
            (f"quixbugs-{prog}", buggy, False),
            (f"quixbugs-{prog}-fixed", correct, True),
        ):
            baseline, _ = _run_source(prog, source, cases, buggy_path)
            mutants = generate_mutants(source, limit=MUTANT_CAP)
            for m in mutants:
                res, cov = _run_source(prog, m["source"], cases, buggy_path)
                try:
                    meta = node_metadata(source, m["line"], m["mutation_type"], m["detail"])
                except Exception:
                    meta = {"ast_depth": 0, "parent_node_type": "unknown"}
                for tid in res:
                    rows.append({
                        "source_version": version,
                        "mutant_id": f"{version}::{m['mutant_id']}",
                        "line_number": m["line"],
                        "file": f"{prog}.py",
                        "test_id": tid,
                        "mutation_type": m["mutation_type"],
                        "mutated_operator": m["operator"],
                        "replacement_operator": m["detail"],
                        "ast_depth": meta["ast_depth"],
                        "parent_node_type": meta["parent_node_type"],
                        "test_covers_mutation": int(m["line"] in cov.get(tid, set())),
                        "baseline_test_result": baseline[tid],
                        "outcome_changed": int(res[tid] != baseline[tid]),
                    })
            if not is_fixed:
                for line in fault_lines:
                    fault_rows.append({
                        "source_version": version,
                        "file": f"{prog}.py",
                        "fault_line": line,
                    })
    finally:
        buggy_path.write_text(original)
        _purge()
    return rows, fault_rows


def main() -> int:
    warnings.filterwarnings("ignore")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="only first N programs (debug)")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "quixbugs")
    args = parser.parse_args()

    if SANDBOX.exists():
        shutil.rmtree(SANDBOX)
    shutil.copytree(QUIX, SANDBOX)
    sys.path.insert(0, str(SANDBOX))

    progs = sorted(p.stem for p in (SANDBOX / "python_programs").glob("*.py")
                   if not p.stem.endswith("_test") and p.stem != "node")
    if args.limit:
        progs = progs[: args.limit]

    all_rows: list[dict] = []
    all_faults: list[dict] = []
    from multiprocessing import Process

    def _job(prog: str, out_path: str) -> None:
        try:
            rows, faults = build_program(prog)
            with open(out_path, "wb") as handle:
                pickle.dump((rows, faults), handle)
        except Exception:  # noqa: BLE001
            pass

    for i, prog in enumerate(progs, 1):
        if prog in SKIP_PROGRAMS:
            print(f"  SKIP {prog}: exponential recursion", flush=True)
            continue
        out_path = SANDBOX / f"_result_{prog}.pkl"
        out_path.unlink(missing_ok=True)
        proc = Process(target=_job, args=(prog, str(out_path)))
        proc.start()
        proc.join(PROGRAM_TIMEOUT)
        if proc.is_alive():
            proc.terminate()
            proc.join()
            print(f"  SKIP {prog}: timeout ({PROGRAM_TIMEOUT}s)", flush=True)
            continue
        if not out_path.exists():
            print(f"  SKIP {prog}: build error", flush=True)
            continue
        with out_path.open("rb") as handle:
            rows, faults = pickle.load(handle)
        out_path.unlink(missing_ok=True)
        all_rows.extend(rows)
        all_faults.extend(faults)
        print(f"  [{i}/{len(progs)}] {prog}: {len(rows)} rows, {len(faults)} fault lines",
              flush=True)

    args.out.mkdir(parents=True, exist_ok=True)
    pairs = pd.DataFrame(all_rows)
    faults = pd.DataFrame(all_faults)
    pairs.to_csv(args.out / "pairs.csv", index=False)
    faults.to_csv(args.out / "fault_labels.csv", index=False)
    if pairs.empty:
        print("No rows produced (all programs skipped).")
        return 0
    print(f"\nWrote {len(pairs)} pairs across {pairs['source_version'].nunique()} versions "
          f"and {len(faults)} fault lines -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
