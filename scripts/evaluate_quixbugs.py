"""Evaluate SBFL / MBFL-real / ML-PMT / Hybrid on the QuixBugs corpus.

Kept separate from the BugsInPy evaluation. SBFL needs per-test line coverage,
which is recomputed here by running each buggy program's JSON test cases under
coverage (with per-test timeouts). MBFL-real and ML-PMT reuse the corpus labels
and the shared model.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_quixbugs import (
    QUIX,
    SANDBOX,
    _load_cases,
    _purge,
    _run_source,
)
from scripts.evaluate_baselines import metallaxis_ranking, muse_ranking, predict_ranking
from scripts.evaluate_localization import rank_metrics
from ml_pmt import OutcomeChangeModel
from ml_pmt.ranker import line_aggregates


def _spectrum(prog: str, buggy: str, cases: list, path: Path) -> tuple[pd.DataFrame, dict]:
    baseline, covered = _run_source(prog, buggy, cases, path)
    failing = [t for t, r in baseline.items() if r == "fail"]
    passing = [t for t, r in baseline.items() if r == "pass"]
    all_lines = set().union(*covered.values()) if covered else set()
    rows = []
    for line in sorted(all_lines):
        a = sum(1 for t in failing if line in covered.get(t, set()))
        b = sum(1 for t in passing if line in covered.get(t, set()))
        c, e = len(failing) - a, len(passing) - b
        ochiai = a / np.sqrt((a + b) * (a + c)) if (a + b) * (a + c) > 0 else 0.0
        pos = a / (a + c) if a + c > 0 else 0.0
        neg = b / (b + e) if b + e > 0 else 0.0
        tarantula = pos / (pos + neg) if (pos + neg) > 0 else 0.0
        rows.append({"line_number": line, "file": f"{prog}.py",
                     "ochiai": float(ochiai), "tarantula": float(tarantula)})
    return pd.DataFrame(rows), baseline


def _norm(s: pd.Series) -> pd.Series:
    spread = s.max() - s.min()
    return (s - s.min()) / spread if spread > 0 else s * 0.0


def _hybrid(pairs, variant_id, spectrum, baseline) -> pd.DataFrame:
    variant = pairs[pairs.source_version == variant_id]
    bug_key = variant_id.removesuffix("-fixed")
    train = pairs[~pairs.source_version.str.removesuffix("-fixed").eq(bug_key)]
    model = OutcomeChangeModel(random_state=42).fit(train)
    probs = model.predict_probabilities(variant)
    agg = line_aggregates(variant, probs, collapse="max")
    F = sum(1 for r in baseline.values() if r == "fail")
    mut = agg["f_killed"] / np.sqrt(
        np.maximum(F, 1) * (agg["f_killed"] + agg["p_killed"])
    )
    mut_by_line = dict(zip(agg["line_number"], mut))
    spec = spectrum.copy()
    spec["mut_score"] = spec["line_number"].map(mut_by_line).fillna(0.0)
    spec["hybrid"] = np.maximum(_norm(spec["ochiai"]), _norm(spec["mut_score"]))
    return spec.loc[:, ["line_number", "file", "hybrid"]].rename(
        columns={"hybrid": "suspiciousness"}
    )


def main() -> int:
    warnings.filterwarnings("ignore")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=Path, default=ROOT / "data/quixbugs/pairs.csv")
    parser.add_argument("--faults", type=Path, default=ROOT / "data/quixbugs/fault_labels.csv")
    args = parser.parse_args()

    pairs = pd.read_csv(args.pairs)
    faults = pd.read_csv(args.faults)

    if SANDBOX.exists():
        shutil.rmtree(SANDBOX)
    shutil.copytree(QUIX, SANDBOX)
    sys.path.insert(0, str(SANDBOX))

    records = []
    for variant_id, group in faults.groupby("source_version"):
        variant_id = str(variant_id)
        prog = variant_id.removeprefix("quixbugs-")
        cases = _load_cases(prog)
        if cases is None:
            continue
        path = SANDBOX / "python_programs" / f"{prog}.py"
        buggy = path.read_text()
        fault_lines = sorted((str(f), int(l)) for f, l in zip(group["file"], group["fault_line"]))
        try:
            spectrum, baseline = _spectrum(prog, buggy, cases, path)
        except Exception as exc:  # noqa: BLE001
            print(f"  SKIP {variant_id}: {type(exc).__name__}: {str(exc)[:60]}", flush=True)
            continue
        finally:
            path.write_text(buggy)
            _purge()
        if spectrum.empty:
            print(f"  EMPTY {variant_id} (no coverage)", flush=True)
            continue

        rankings = {
            "SBFL-ochiai": spectrum.loc[:, ["line_number", "file", "ochiai"]].rename(
                columns={"ochiai": "suspiciousness"}),
            "SBFL-tarantula": spectrum.loc[:, ["line_number", "file", "tarantula"]].rename(
                columns={"tarantula": "suspiciousness"}),
            "MBFL-real": metallaxis_ranking(pairs, variant_id),
            "MUSE": muse_ranking(pairs, variant_id),
            "ML-PMT": predict_ranking(pairs, variant_id, 42),
        }
        rankings["Hybrid"] = _hybrid(pairs, variant_id, spectrum, baseline)
        for method, ranking in rankings.items():
            ranking = ranking.sort_values(
                ["suspiciousness", "line_number"], ascending=[False, True],
                ignore_index=True)
            m = rank_metrics(ranking, fault_lines)
            m["method"] = method
            m["source_version"] = variant_id
            records.append(m)
        print(f"  {variant_id} done", flush=True)

    df = pd.DataFrame(records)
    agg = df.groupby("method").agg(
        top1=("top1", "mean"), top5=("top5", "mean"),
        top10=("top10", "mean"), mrr=("mrr", "mean"),
    ).round(3)
    print("\n=== QuixBugs aggregate (all bugs) ===")
    print(agg.sort_values("mrr", ascending=False).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
