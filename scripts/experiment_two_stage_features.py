"""Block-4 diagnostic: do richer line features help the two-stage ranker?

Single leave-one-bug-out pair predictions (cheap proxy for the nested LOO), then
an LOO RandomForest ranker trained on either the OLD 13 line features or the NEW
18 (adding probability-distribution stats + operator diversity). Reports
overall and expressible-subset MRR/top-k with bootstrap 95% CIs.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml_pmt import OutcomeChangeModel
from ml_pmt.ranker import (
    EXTENDED_LINE_FEATURE_COLUMNS,
    LINE_FEATURE_COLUMNS,
    line_aggregates,
)
from scripts._common import bootstrap_ci, is_expressible
from scripts.evaluate_localization import rank_metrics

OLD_FEATURES = list(LINE_FEATURE_COLUMNS)
NEW_FEATURES = list(EXTENDED_LINE_FEATURE_COLUMNS)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pairs", type=Path, default=ROOT / "data" / "pairs.csv")
    ap.add_argument("--faults", type=Path, default=ROOT / "data" / "fault_labels.csv")
    ap.add_argument("--label", default="corpus")
    ap.add_argument("--bootstrap", type=int, default=2000)
    args = ap.parse_args()

    pairs = pd.read_csv(args.pairs)
    faults = pd.read_csv(args.faults)
    for d in (pairs, faults):
        d["source_version"] = d["source_version"].astype(str)
        d["file"] = d["file"].astype(str)

    vids = sorted(set(faults["source_version"]))
    faults_by_vid = {
        vid: sorted(
            (str(f), int(line))
            for f, line in zip(g["file"], g["fault_line"])
        )
        for vid, g in faults.groupby("source_version")
    }

    # Single LOO: pair model trained on all-other-bugs, predict this bug.
    all_features = []
    expr = {}
    for i, vid in enumerate(vids, 1):
        bug_key = vid.removesuffix("-fixed")
        train = pairs[pairs["source_version"].str.removesuffix("-fixed") != bug_key]
        cand = pairs[pairs["source_version"] == vid]
        model = OutcomeChangeModel(random_state=42).fit(train)
        probs = model.predict_probabilities(cand)
        feats = line_aggregates(cand, probs)
        fl = faults_by_vid[vid]
        fault_set = set(fl)
        if "file" in feats.columns:
            feats["is_fault"] = [
                int((str(f), int(l)) in fault_set)
                for f, l in zip(feats["file"], feats["line_number"])
            ]
        else:
            feats["is_fault"] = feats["line_number"].astype(int).isin(
                [l for _, l in fault_set]
            ).astype(int)
        feats["source_version"] = vid
        all_features.append(feats)
        expr[vid] = is_expressible(cand, fl)
        print(f"[{i}/{len(vids)}] {vid} predicted (expr={expr[vid]})", flush=True)

    data = pd.concat(all_features, ignore_index=True)

    print(f"\n=== {args.label} — two-stage features (MRR, bootstrap 95% CI) ===")
    print(f"{'features':10s} {'all MRR':>8s} {'95% CI':>16s} "
          f"{'expr MRR':>9s} {'95% CI':>16s} {'top1':>5s} {'top5':>5s} {'top10':>5s}")
    for name, cols in [("old (13)", OLD_FEATURES), ("new (18)", NEW_FEATURES)]:
        records = []
        for vid in vids:
            held = data[data["source_version"] == vid]
            train_rows = data[data["source_version"] != vid]
            rf = RandomForestClassifier(
                n_estimators=200, class_weight="balanced", random_state=42
            )
            rf.fit(train_rows[cols], train_rows["is_fault"])
            proba = rf.predict_proba(held[cols])
            held = held.copy()
            held["suspiciousness"] = proba[:, 1] if proba.shape[1] > 1 else proba[:, 0]
            ranked = held.sort_values(
                ["suspiciousness", "line_number"], ascending=[False, True],
                ignore_index=True,
            )
            m = rank_metrics(ranked, faults_by_vid[vid])
            m["expressible"] = expr[vid]
            m["source_version"] = vid
            records.append(m)
        df = pd.DataFrame(records)
        all_v = df["mrr"].tolist()
        ex_v = df[df["expressible"]]["mrr"].tolist()
        alo, ahi = bootstrap_ci(all_v, args.bootstrap)
        elo, ehi = bootstrap_ci(ex_v, args.bootstrap)
        print(f"{name:10s} {np.mean(all_v):8.3f} [{alo:5.3f},{ahi:5.3f}] "
              f"{np.mean(ex_v) if ex_v else float('nan'):9.3f} "
              f"[{elo:5.3f},{ehi:5.3f}] {df['top1'].mean():5.2f} "
              f"{df['top5'].mean():5.2f} {df['top10'].mean():5.2f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
