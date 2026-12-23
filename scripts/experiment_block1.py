"""Block 1: aggregation, calibration, and repair variants on a corpus.

Reports overall and expressible-subset MRR with bootstrap 95% CIs.
Works on any pairs/fault-labels CSV pair (BugsInPy or QuixBugs).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml_pmt import OutcomeChangeModel
from scripts._common import bootstrap_ci, is_expressible
from scripts.evaluate_localization import rank_metrics
from scripts.experiment_aggregation import _rank_lines
from scripts.experiment_repair_model import score_and_rank

AGGS = ["mean", "max", "softor", "top2", "median"]
CALIBRATIONS = [None, "sigmoid", "isotonic"]
REPAIRS = ["A_full+standard", "B_full+failonly", "C_failtrain+failonly"]


def _preds(cand: pd.DataFrame, probs: np.ndarray) -> pd.DataFrame:
    out = cand[["file", "line_number", "test_id", "mutated_operator"]].copy()
    out["probability"] = probs
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", required=True)
    ap.add_argument("--faults", required=True)
    ap.add_argument("--label", default="corpus")
    ap.add_argument("--bootstrap", type=int, default=2000)
    args = ap.parse_args()

    pairs = pd.read_csv(args.pairs)
    faults = pd.read_csv(args.faults)
    for d in (pairs, faults):
        d["source_version"] = d["source_version"].astype(str)
        d["file"] = d["file"].astype(str)

    vids = sorted(set(faults["source_version"]))
    per_bug: list[dict] = []
    for i, vid in enumerate(vids, 1):
        g = faults[faults["source_version"] == vid]
        fl = sorted((str(f), int(l)) for f, l in zip(g.file, g.fault_line))
        bug = vid.removesuffix("-fixed")
        cand = pairs[pairs["source_version"] == vid]
        train = pairs[~pairs["source_version"].str.removesuffix("-fixed").eq(bug)]
        baseline = dict(zip(cand["test_id"], cand["baseline_test_result"]))
        expr = is_expressible(cand, fl)

        model = OutcomeChangeModel(random_state=42).fit(train)
        probs = model.predict_probabilities(cand)
        preds = _preds(cand, probs)

        rec: dict = {"vid": vid, "expr": expr}

        for agg in AGGS:
            rk = _rank_lines(preds, baseline, agg)
            rec[f"agg:{agg}"] = rank_metrics(rk, fl)["mrr"]

        for cal in CALIBRATIONS:
            if cal is None:
                p = probs
            else:
                m = OutcomeChangeModel(random_state=42, calibration=cal).fit(train)
                p = m.predict_probabilities(cand)
            rk = _rank_lines(_preds(cand, p), baseline, "mean")
            rec[f"cal:{cal}"] = rank_metrics(rk, fl)["mrr"]

        rec["repair:A_full+standard"] = rank_metrics(
            score_and_rank(preds, baseline, "standard"), fl
        )["mrr"]
        rec["repair:B_full+failonly"] = rank_metrics(
            score_and_rank(preds, baseline, "failonly"), fl
        )["mrr"]
        fail_train = train[train["baseline_test_result"] == "fail"]
        fail_cand = cand[cand["baseline_test_result"] == "fail"]
        fail_model = OutcomeChangeModel(random_state=42).fit(fail_train)
        fprobs = fail_model.predict_probabilities(fail_cand)
        rec["repair:C_failtrain+failonly"] = rank_metrics(
            score_and_rank(_preds(fail_cand, fprobs), baseline, "failonly"), fl
        )["mrr"]

        per_bug.append(rec)
        print(f"[{i}/{len(vids)}] {vid} expr={expr}", flush=True)

    df = pd.DataFrame(per_bug)
    methods = (
        [f"agg:{a}" for a in AGGS]
        + [f"cal:{c}" for c in CALIBRATIONS]
        + [f"repair:{r}" for r in REPAIRS]
    )
    print(f"\n=== {args.label} — overall vs expressible (MRR, bootstrap 95% CI) ===")
    print(f"{'method':32s} {'all MRR':>8s} {'95% CI':>16s} {'expr MRR':>9s} {'95% CI':>16s} {'n_expr':>6s}")
    for m in methods:
        all_v = df[m].tolist()
        ex_v = df[df.expr][m].tolist()
        alo, ahi = bootstrap_ci(all_v, args.bootstrap)
        elo, ehi = bootstrap_ci(ex_v, args.bootstrap)
        print(
            f"{m:32s} {np.mean(all_v):8.3f} [{alo:5.3f},{ahi:5.3f}] "
            f"{np.mean(ex_v):9.3f} [{elo:5.3f},{ehi:5.3f}] {len(ex_v):6d}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
