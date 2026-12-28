"""Evaluate ML-PMT against SBFL and MBFL baselines on a Java/Defects4J corpus.

Reads the pair/fault CSVs produced by ``java-spike`` plus the per-test
``coverage.csv`` sidecar. Reports per-method overall and expressible-subset
metrics with bootstrap 95% CIs, both on the mutant-line ranking and on the full
covered-line universe (SBFL floor), with strict/nearby/any-line expressibility
flags.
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
from ml_pmt.localization import sort_ranking
from ml_pmt.ranker import line_aggregates
from scripts._common import bootstrap_ci, is_expressible
from scripts.evaluate_baselines import (
    metallaxis_ranking,
    muse_ranking,
    predict_ranking,
)
from scripts.evaluate_localization import (
    apply_full_universe_floor,
    rank_metrics,
)

NEARBY_WINDOW = 5

METHOD_ORDER = [
    "Hybrid (SBFL+pred)",
    "ML-PMT (predicted)",
    "MBFL-real (Metallaxis)",
    "MBFL-real (MUSE)",
    "SBFL-ochiai",
    "SBFL-tarantula",
]


def _file_matches(file_a: str, file_b: str) -> bool:
    if file_a == file_b:
        return True
    return file_a.endswith("/" + file_b) or file_b.endswith("/" + file_a)


def sbfl_from_coverage(
    coverage: pd.DataFrame,
    variant_id: str,
    fault_files: list[str],
    baseline: dict[str, str],
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Compute SBFL Ochiai/Tarantula spectra from persisted per-test coverage."""
    variant_cov = coverage[coverage["source_version"] == variant_id]
    failing = {tid for tid, result in baseline.items() if result == "fail"}
    passing = {tid for tid, result in baseline.items() if result == "pass"}
    covered: dict[tuple[str, int], set[str]] = {}
    for row in variant_cov.itertuples(index=False):
        if not any(_file_matches(str(row.file), ff) for ff in fault_files):
            continue
        covered.setdefault((str(row.file), int(row.line_number)), set()).add(
            str(row.test_id)
        )
    rows = []
    for (file, line), covering in covered.items():
        a = len(failing & covering)
        b = len(passing & covering)
        if a + b == 0:
            continue
        c = len(failing) - a
        e = len(passing) - b
        ochiai_den = np.sqrt((a + b) * (a + c))
        ochiai = a / ochiai_den if ochiai_den > 0 else 0.0
        positive = a / (a + c) if a + c > 0 else 0.0
        negative = b / (b + e) if b + e > 0 else 0.0
        tarantula_den = positive + negative
        tarantula = positive / tarantula_den if tarantula_den > 0 else 0.0
        rows.append(
            {
                "file": file,
                "line_number": line,
                "a": a,
                "b": b,
                "ochiai": float(ochiai),
                "tarantula": float(tarantula),
            }
        )
    spectrum = pd.DataFrame(rows)
    rankings: dict[str, pd.DataFrame] = {}
    for method in ("ochiai", "tarantula"):
        if spectrum.empty:
            rankings[method] = pd.DataFrame(
                columns=["file", "line_number", "suspiciousness"]
            )
        else:
            rankings[method] = sort_ranking(
                spectrum.loc[:, ["file", "line_number", method]].rename(
                    columns={method: "suspiciousness"}
                )
            )
    return rankings, spectrum


def _normalize(series: pd.Series) -> pd.Series:
    spread = series.max() - series.min()
    return (
        (series - series.min()) / spread if spread > 0 else series * 0.0
    )


def hybrid_java_ranking(
    pairs: pd.DataFrame,
    variant_id: str,
    spectrum: pd.DataFrame,
    baseline: dict[str, str],
    random_state: int = 42,
) -> pd.DataFrame:
    """Max-normalized fusion of SBFL Ochiai and predicted mutation score."""
    if spectrum.empty:
        return pd.DataFrame(columns=["file", "line_number", "suspiciousness"])
    variant = pairs[pairs["source_version"] == variant_id]
    bug_key = variant_id.removesuffix("-fixed")
    train = pairs[
        ~pairs["source_version"].str.removesuffix("-fixed").eq(bug_key)
    ]
    model = OutcomeChangeModel(random_state=random_state).fit(train)
    probabilities = model.predict_probabilities(variant)
    aggregates = line_aggregates(variant, probabilities, collapse="max")
    failing_count = sum(1 for result in baseline.values() if result == "fail")
    mutation_score = aggregates["f_killed"] / np.sqrt(
        np.maximum(failing_count, 1)
        * (aggregates["f_killed"] + aggregates["p_killed"])
    )
    by_key: dict[tuple[str, int], float] = {}
    for file, line, value in zip(
        aggregates["file"], aggregates["line_number"], mutation_score
    ):
        by_key[(str(file), int(line))] = float(value)

    def _mutation_for(file: str, line: int) -> float:
        for (agg_file, agg_line), value in by_key.items():
            if agg_line == line and _file_matches(file, agg_file):
                return value
        return 0.0

    fused = spectrum.copy()
    fused["mut_score"] = [
        _mutation_for(str(file), int(line))
        for file, line in zip(fused["file"], fused["line_number"])
    ]
    fused["hybrid"] = np.maximum(
        _normalize(fused["ochiai"]), _normalize(fused["mut_score"])
    )
    return sort_ranking(
        fused.loc[:, ["file", "line_number", "hybrid"]].rename(
            columns={"hybrid": "suspiciousness"}
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--faults", type=Path, required=True)
    parser.add_argument("--coverage", type=Path, default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    pairs = pd.read_csv(args.pairs)
    faults = pd.read_csv(args.faults)
    pairs["source_version"] = pairs["source_version"].astype(str)
    faults["source_version"] = faults["source_version"].astype(str)
    pairs["file"] = pairs["file"].astype(str)
    faults["file"] = faults["file"].astype(str)
    coverage_path = args.coverage or (args.pairs.parent / "coverage.csv")
    coverage = (
        pd.read_csv(coverage_path) if coverage_path.exists() else None
    )
    if coverage is None:
        print(f"WARNING: coverage sidecar not found at {coverage_path}; "
              "SBFL/Hybrid will be skipped.", flush=True)
    else:
        coverage["source_version"] = coverage["source_version"].astype(str)
        coverage["test_id"] = coverage["test_id"].astype(str)
        coverage["file"] = coverage["file"].astype(str)

    records = []
    for variant_id, group in faults.groupby("source_version"):
        variant_id = str(variant_id)
        fault_lines = sorted(
            (str(f), int(line))
            for f, line in zip(group["file"], group["fault_line"])
        )
        variant = pairs[pairs["source_version"] == variant_id]
        if variant.empty:
            continue
        baseline = dict(
            zip(
                variant["test_id"],
                variant["baseline_test_result"],
                strict=True,
            )
        )
        fault_files = sorted(set(group["file"].astype(str)))
        rankings: dict[str, pd.DataFrame] = {
            "ML-PMT (predicted)": predict_ranking(
                pairs, variant_id, args.seed
            ),
            "MBFL-real (Metallaxis)": metallaxis_ranking(pairs, variant_id),
            "MBFL-real (MUSE)": muse_ranking(pairs, variant_id),
        }
        spectrum = None
        if coverage is not None:
            sbfl_rankings, spectrum = sbfl_from_coverage(
                coverage, variant_id, fault_files, baseline
            )
            rankings["SBFL-ochiai"] = sbfl_rankings["ochiai"]
            rankings["SBFL-tarantula"] = sbfl_rankings["tarantula"]
            rankings["Hybrid (SBFL+pred)"] = hybrid_java_ranking(
                pairs, variant_id, spectrum, baseline, args.seed
            )
        expressible = is_expressible(variant, fault_lines)
        failed_flips = variant[
            (variant["outcome_changed"] == 1)
            & (variant["baseline_test_result"] == "fail")
        ]
        expressible_any_line = not failed_flips.empty
        nearby_targets: list[tuple[str, int]] = []
        for file, line in fault_lines:
            for delta in range(-NEARBY_WINDOW, NEARBY_WINDOW + 1):
                if line + delta > 0:
                    nearby_targets.append((file, line + delta))
        expressible_nearby = expressible
        if not expressible_nearby:
            for row in failed_flips.drop_duplicates(
                ["file", "line_number"]
            ).itertuples(index=False):
                if any(
                    int(row.line_number) == line
                    and _file_matches(str(row.file), file)
                    for file, line in nearby_targets
                ):
                    expressible_nearby = True
                    break
        rankings_by_universe: dict[str, dict[str, pd.DataFrame]] = {
            "mutants": rankings
        }
        if spectrum is not None and not spectrum.empty:
            rankings_by_universe["covered"] = {
                method: apply_full_universe_floor(ranking, spectrum)
                for method, ranking in rankings.items()
            }
        for universe, universe_rankings in rankings_by_universe.items():
            for method in METHOD_ORDER:
                if method not in universe_rankings:
                    continue
                ranking = universe_rankings[method]
                metrics = rank_metrics(ranking, fault_lines)
                metrics.update(
                    {
                        "method": method,
                        "source_version": variant_id,
                        "universe": universe,
                        "num_ranked": len(ranking),
                        "expressible": expressible,
                        "expressible_nearby": expressible_nearby,
                        "expressible_any_line": expressible_any_line,
                    }
                )
                records.append(metrics)

    results = pd.DataFrame(records)
    if results.empty:
        print("No evaluable bugs found.")
        return 1
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        results.to_csv(args.out, index=False)

    buggy = results[~results["source_version"].str.endswith("-fixed")]
    methods = [
        method for method in METHOD_ORDER if method in set(results["method"])
    ]
    bug_level = buggy.drop_duplicates("source_version")
    n_total = bug_level["source_version"].nunique()
    n_expr = int(bug_level["expressible"].sum())
    n_near = int(bug_level["expressible_nearby"].sum())
    n_any = int(bug_level["expressible_any_line"].sum())
    print(
        f"Bugs: {n_total} total | strict expressible: {n_expr} | "
        f"nearby (±{NEARBY_WINDOW} lines): {n_near} | "
        f"any-line fail→pass flip: {n_any}"
    )

    def _summary(frame: pd.DataFrame, label: str) -> None:
        print(f"\n=== {label} ===")
        print(
            f"{'method':26s} {'n':>3s} {'top1':>5s} {'top5':>5s} "
            f"{'top10':>5s} {'MRR':>6s} {'95% CI':>15s} {'EXAM':>6s}"
        )
        for method in methods:
            sub = frame[frame["method"] == method]
            if sub.empty:
                continue
            mrr_values = sub["mrr"].tolist()
            lo, hi = bootstrap_ci(mrr_values, args.bootstrap)
            print(
                f"{method:26s} {len(sub):3d} {sub['top1'].mean():5.2f} "
                f"{sub['top5'].mean():5.2f} {sub['top10'].mean():5.2f} "
                f"{sub['mrr'].mean():6.3f} [{lo:5.3f},{hi:5.3f}] "
                f"{sub['exam'].mean():6.3f}"
            )

    for universe, label in (
        ("mutants", "mutant-line ranking"),
        ("covered", "full covered-line universe"),
    ):
        subset = buggy[buggy["universe"] == universe]
        if subset.empty:
            continue
        _summary(subset, f"Overall — {label}")
        _summary(
            subset[subset["expressible"]],
            f"Expressible subset ({n_expr}/{n_total}) — {label}",
        )
    print("\nPer-bug ranks (mutant-line ranking):")
    mutant_buggy = buggy[buggy["universe"] == "mutants"]
    wide = mutant_buggy.pivot_table(
        index="source_version",
        columns="method",
        values="rank",
        aggfunc="first",
    )
    print(wide.to_string())
    if "covered" in set(buggy["universe"]):
        print("\nPer-bug ranks (full covered-line universe):")
        covered_buggy = buggy[buggy["universe"] == "covered"]
        wide_covered = covered_buggy.pivot_table(
            index="source_version",
            columns="method",
            values="rank",
            aggfunc="first",
        )
        print(wide_covered.to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
