"""Block-4 experiment: static propagation/observability features for ML-PMT.

Joins ``features.flow`` static AST features on top of the existing pair corpus
(no mutant re-execution) and compares leave-one-bug-out fault localization with
the default 7-feature pair model versus the same model with the propagation
features added.

Reports overall and expressible-subset MRR/top-k with bootstrap 95% CIs.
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

from features.flow import FLOW_FEATURE_COLUMNS, attach_flow_features
from ml_pmt import OutcomeChangeModel, predict_and_rank
from ml_pmt.localization import sort_ranking
from ml_pmt.ranker import LINE_FEATURE_COLUMNS, line_aggregates
from scripts._common import bootstrap_ci, is_expressible
from scripts.evaluate_localization import rank_metrics

BUGSINPY_WORK = ROOT / "benchmarks" / "work"
QUIXBUGS_ROOT = ROOT / "benchmarks" / "QuixBugs"


def bugsinpy_resolver(source_version: str, file: str) -> str | None:
    """Resolve a BugsInPy variant's source file from ``benchmarks/work``."""
    variant = str(source_version)
    is_fixed = variant.endswith("-fixed")
    base = variant.removesuffix("-fixed")
    project, bug = base.split("-", 1)
    dir_name = f"{project}_{bug}" + ("_fixed" if is_fixed else "")
    path = BUGSINPY_WORK / dir_name / project / file
    return path.read_text() if path.exists() else None


def quixbugs_resolver(source_version: str, file: str) -> str | None:
    """Resolve a QuixBugs variant's source file from the checked-out repo."""
    variant = str(source_version).removeprefix("quixbugs-")
    is_fixed = variant.endswith("-fixed")
    prog = variant.removesuffix("-fixed")
    folder = "correct_python_programs" if is_fixed else "python_programs"
    path = QUIXBUGS_ROOT / folder / file
    if not path.exists():
        path = QUIXBUGS_ROOT / folder / f"{prog}.py"
    return path.read_text() if path.exists() else None


def attach_for_corpus(pairs: pd.DataFrame, corpus: str) -> pd.DataFrame:
    resolver = {
        "bugsinpy": bugsinpy_resolver,
        "quixbugs": quixbugs_resolver,
    }[corpus]
    return attach_flow_features(pairs, resolver)


def _evaluate_model(
    pairs: pd.DataFrame,
    faults: pd.DataFrame,
    variant_id: str,
    feature_names: tuple[str, ...],
) -> tuple[dict, bool]:
    bug_key = variant_id.removesuffix("-fixed")
    train = pairs[~pairs["source_version"].str.removesuffix("-fixed").eq(bug_key)]
    candidates = pairs[pairs["source_version"] == variant_id]
    model = OutcomeChangeModel(
        random_state=42, extra_numeric_features=feature_names
    ).fit(train)
    baseline = dict(
        zip(candidates["test_id"], candidates["baseline_test_result"], strict=True)
    )
    ranking = predict_and_rank(model, candidates, baseline)
    group = faults[faults["source_version"] == variant_id]
    fault_lines = [
        (str(f), int(line)) for f, line in zip(group["file"], group["fault_line"])
    ]
    metrics = rank_metrics(ranking, fault_lines)
    return metrics, is_expressible(candidates, fault_lines)


def evaluate_two_stage_with_flow(
    enriched: pd.DataFrame,
    faults: pd.DataFrame,
    corpus: str,
    *,
    bootstrap: int,
) -> None:
    """Stage-2 line ranker with flow features added to the 13 line features.

    Reuses single-LOO default pair-model probabilities (as in
    ``experiment_two_stage_features.py``) and merges per-line flow columns.
    """
    vids = sorted(set(faults["source_version"]))
    faults_by_vid = {
        vid: sorted(
            (str(f), int(line))
            for f, line in zip(g["file"], g["fault_line"])
        )
        for vid, g in faults.groupby("source_version")
    }
    all_features = []
    expr: dict[str, bool] = {}
    for vid in vids:
        bug_key = vid.removesuffix("-fixed")
        train = enriched[
            enriched["source_version"].str.removesuffix("-fixed") != bug_key
        ]
        cand = enriched[enriched["source_version"] == vid]
        model = OutcomeChangeModel(random_state=42).fit(train)
        probs = model.predict_probabilities(cand)
        feats = line_aggregates(cand, probs)
        flow_by_line = cand.groupby(["file", "line_number"])[list(FLOW_FEATURE_COLUMNS)].first()
        feats = feats.merge(
            flow_by_line.reset_index(), on=["file", "line_number"], how="left"
        )
        for column in FLOW_FEATURE_COLUMNS:
            feats[column] = feats[column].fillna(0).astype(int)
        fault_set = set(faults_by_vid[vid])
        feats["is_fault"] = [
            int((str(f), int(l)) in fault_set)
            for f, l in zip(feats["file"], feats["line_number"])
        ]
        feats["source_version"] = vid
        all_features.append(feats)
        expr[vid] = is_expressible(cand, faults_by_vid[vid])

    data = pd.concat(all_features, ignore_index=True)
    base_cols = list(LINE_FEATURE_COLUMNS)
    flow_cols = base_cols + list(FLOW_FEATURE_COLUMNS)
    configs = [("two-stage 13", base_cols), ("+flow 29", flow_cols)]

    print(f"\n=== {corpus} — stage-2 line ranker + flow (LOO, bootstrap 95% CI) ===")
    print(
        f"{'features':14s} {'all MRR':>8s} {'95% CI':>16s} "
        f"{'expr MRR':>9s} {'95% CI':>16s} {'top1':>5s} {'top5':>5s} {'top10':>5s}"
    )
    for name, cols in configs:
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
            held["suspiciousness"] = (
                proba[:, 1] if proba.shape[1] > 1 else proba[:, 0]
            )
            ranked = sort_ranking(held)
            m = rank_metrics(ranked, faults_by_vid[vid])
            m["expressible"] = expr[vid]
            m["source_version"] = vid
            records.append(m)
        df = pd.DataFrame(records)
        all_v = df["mrr"].tolist()
        ex_v = df[df["expressible"]]["mrr"].tolist()
        alo, ahi = bootstrap_ci(all_v, bootstrap)
        elo, ehi = bootstrap_ci(ex_v, bootstrap)
        print(
            f"{name:14s} {np.mean(all_v):8.3f} [{alo:5.3f},{ahi:5.3f}] "
            f"{np.mean(ex_v) if ex_v else float('nan'):9.3f} "
            f"[{elo:5.3f},{ehi:5.3f}] {df['top1'].mean():5.2f} "
            f"{df['top5'].mean():5.2f} {df['top10'].mean():5.2f}",
            flush=True,
        )


def evaluate_corpus(
    pairs: pd.DataFrame,
    faults: pd.DataFrame,
    corpus: str,
    *,
    bootstrap: int,
    stage: str = "both",
) -> None:
    pairs = pairs.copy()
    pairs["source_version"] = pairs["source_version"].astype(str)
    faults = faults.copy()
    faults["source_version"] = faults["source_version"].astype(str)

    enriched = attach_for_corpus(pairs, corpus)
    if stage in ("two-stage", "both"):
        evaluate_two_stage_with_flow(
            enriched, faults, corpus, bootstrap=bootstrap
        )
    if stage == "two-stage":
        return
    vids = sorted(set(faults["source_version"]))
    configs = [
        ("default (7)", ()),
        ("+flow (23)", tuple(FLOW_FEATURE_COLUMNS)),
    ]
    rows: dict[str, list[dict]] = {name: [] for name, _ in configs}
    expressible: dict[str, bool] = {}

    for i, vid in enumerate(vids, 1):
        for name, extra in configs:
            metrics, expr = _evaluate_model(enriched, faults, vid, extra)
            metrics["source_version"] = vid
            rows[name].append(metrics)
            expressible[vid] = expr
        print(
            f"[{i}/{len(vids)}] {corpus} {vid} "
            f"expr={expressible[vid]}",
            flush=True,
        )

    print(f"\n=== {corpus} — static propagation features (LOO, bootstrap 95% CI) ===")
    header = (
        f"{'features':14s} {'all MRR':>8s} {'95% CI':>16s} "
        f"{'expr MRR':>9s} {'95% CI':>16s} {'top1':>5s} {'top5':>5s} {'top10':>5s}"
    )
    print(header)
    for name, _ in configs:
        df = pd.DataFrame(rows[name])
        df["expressible"] = df["source_version"].map(expressible)
        all_v = df["mrr"].tolist()
        expr_df = df[df["expressible"]]
        ex_v = expr_df["mrr"].tolist()
        alo, ahi = bootstrap_ci(all_v, bootstrap)
        elo, ehi = bootstrap_ci(ex_v, bootstrap)
        print(
            f"{name:14s} {np.mean(all_v):8.3f} [{alo:5.3f},{ahi:5.3f}] "
            f"{np.mean(ex_v) if ex_v else float('nan'):9.3f} "
            f"[{elo:5.3f},{ehi:5.3f}] {df['top1'].mean():5.2f} "
            f"{df['top5'].mean():5.2f} {df['top10'].mean():5.2f}",
            flush=True,
        )
    # Per-bug paired delta for the expressible subset (useful for error analysis).
    if configs[1][1]:
        base = {r["source_version"]: r["mrr"] for r in rows[configs[0][0]]}
        aug = {r["source_version"]: r["mrr"] for r in rows[configs[1][0]]}
        deltas = [
            aug[v] - base[v]
            for v in vids
            if expressible.get(v)
        ]
        if deltas:
            dlo, dhi = bootstrap_ci(deltas, bootstrap)
            print(
                f"expressible paired delta (aug - default): "
                f"{np.mean(deltas):+.3f} [{dlo:+.3f},{dhi:+.3f}]"
            )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--corpus", default="both", choices=["bugsinpy", "quixbugs", "both"]
    )
    ap.add_argument("--bugsinpy-pairs", type=Path, default=ROOT / "data" / "pairs.csv")
    ap.add_argument(
        "--bugsinpy-faults", type=Path, default=ROOT / "data" / "fault_labels.csv"
    )
    ap.add_argument(
        "--quixbugs-pairs",
        type=Path,
        default=ROOT / "data" / "quixbugs" / "pairs.csv",
    )
    ap.add_argument(
        "--quixbugs-faults",
        type=Path,
        default=ROOT / "data" / "quixbugs" / "fault_labels.csv",
    )
    ap.add_argument(
        "--stage", default="both", choices=["both", "pair", "two-stage"]
    )
    ap.add_argument("--bootstrap", type=int, default=2000)
    args = ap.parse_args()

    corpora = (
        ["bugsinpy", "quixbugs"] if args.corpus == "both" else [args.corpus]
    )
    for corpus in corpora:
        if corpus == "bugsinpy":
            pairs = pd.read_csv(args.bugsinpy_pairs)
            faults = pd.read_csv(args.bugsinpy_faults)
        else:
            pairs = pd.read_csv(args.quixbugs_pairs)
            faults = pd.read_csv(args.quixbugs_faults)
        evaluate_corpus(
            pairs, faults, corpus, bootstrap=args.bootstrap, stage=args.stage
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
