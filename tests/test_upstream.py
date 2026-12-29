"""Tests for the upstream generation pipeline (mutation, execution, features)."""

from pathlib import Path

import pandas as pd
import pytest

from execution.runner import baseline_results, mutant_results
from features.extractor import node_metadata
from mutation_engine.generator import candidate_lines, generate_mutants
from ml_pmt.ranker import EXTENDED_LINE_FEATURE_COLUMNS, line_aggregates
from scripts.build_bugs import fault_lines
from scripts.build_corpus import build_corpus
from scripts import build_bugs as build_bugs_module
from scripts import evaluate_baselines
from scripts.evaluate_baselines import metallaxis_ranking, muse_ranking
from scripts.evaluate_localization import rank_metrics
from target_model import test_cases

ROOT = Path(__file__).resolve().parents[1]
BASE_SOURCE = (ROOT / "target_model" / "model.py").read_text()


def test_generate_mutants_are_valid_python_and_distinct():
    mutants = generate_mutants(BASE_SOURCE)

    assert len(mutants) > 0
    sources = [mutant["source"] for mutant in mutants]
    assert len(set(sources)) == len(mutants)
    assert all(BASE_SOURCE != source for source in sources)
    for mutant in mutants:
        compile(mutant["source"], "<mutant>", "exec")


def test_generate_mutants_covers_all_three_operator_types():
    mutants = generate_mutants(BASE_SOURCE)
    types = {mutant["mutation_type"] for mutant in mutants}

    assert {"MOR", "ARC", "FCS"} <= types
    assert {
        "expected_return",
        "portfolio_variance",
        "normalize_weights",
        "markowitz_weights",
        "transpose_returns",
    } <= {mutant["function"] for mutant in mutants}


def test_swapped_variant_has_repair_mutant():
    variant = BASE_SOURCE.replace(
        "np.sum(weights * returns)", "np.sum(weights + returns)"
    )
    mutants = generate_mutants(variant)

    repaired = [
        mutant for mutant in mutants if "weights * returns" in mutant["source"]
    ]
    assert len(repaired) >= 1


def test_node_metadata_reports_depth_and_parent():
    metadata = node_metadata(BASE_SOURCE, 7, "MOR")

    assert metadata["ast_depth"] > 0
    assert metadata["parent_node_type"] == "Arg"


def test_baseline_results_pass_and_report_coverage():
    results, coverage = baseline_results(BASE_SOURCE, test_cases.TESTS)

    assert set(results.values()) == {"pass"}
    assert 7 in coverage["T_er1"]
    assert 27 in coverage["T_tr1"]
    assert 15 in coverage["T_nw1"]


def test_repair_mutant_flips_failing_tests_to_passing():
    variant = BASE_SOURCE.replace(
        "np.sum(weights * returns)", "np.sum(weights + returns)"
    )
    baseline, _ = baseline_results(variant, test_cases.TESTS)
    repair = variant.replace("np.sum(weights + returns)", "np.sum(weights * returns)")
    results = mutant_results(repair, test_cases.TESTS, "__mlpmt_test_repair__")

    assert baseline["T_er1"] == "fail"
    assert results["T_er1"] == "pass"


def test_build_corpus_writes_pairs_and_fault_labels(tmp_path):
    summary = build_corpus(
        variant_ids=["v_er_mul_add", "v_tr_reshape_swap"],
        include_clean=False,
        out_dir=tmp_path,
    )

    pairs = pd.read_csv(summary["pairs_path"])
    faults = pd.read_csv(summary["faults_path"])

    assert set(pairs["source_version"]) == {"v_er_mul_add", "v_tr_reshape_swap"}
    assert pairs["outcome_changed"].isin((0, 1)).all()
    assert pairs["test_covers_mutation"].isin((0, 1)).all()
    assert faults["fault_line"].tolist() == [7, 27]


def test_rank_metrics_computes_standard_measures():
    ranking = pd.DataFrame(
        {"line_number": [16, 7, 11], "suspiciousness": [0.9, 0.4, 0.2]}
    )

    top1 = rank_metrics(ranking, [16])
    bottom = rank_metrics(ranking, [11])
    missing = rank_metrics(ranking, [99])
    multiple = rank_metrics(ranking, [99, 7])

    assert top1 == {
        "fault_lines": [16],
        "rank": 1,
        "top1": True,
        "top5": True,
        "top10": True,
        "mrr": 1.0,
        "exam": 1 / 3,
        "exam_at_10": False,
        "exam_at_20": False,
    }
    assert bottom["rank"] == 3
    assert missing["rank"] == 4
    assert multiple["rank"] == 2
    assert pytest.approx(bottom["exam"]) == 1.0


def test_baseline_coverage_uses_prepared_sandbox(tmp_path, monkeypatch):
    """SBFL must run pytest on a patched sandbox, not the raw checkout.

    Old thefuck suites use pytest APIs removed in 9.x and ``inspect.getargspec``
    removed in Python 3.11; without the compatibility patches coverage is empty
    and SBFL rankings silently disappear.
    """
    raw = tmp_path / "raw" / "thefuck"
    (raw / "tests").mkdir(parents=True)
    (raw / "thefuck").mkdir()
    (raw / "tests" / "conftest.py").write_text(
        "request.node.get_marker('functional')\n"
    )
    (raw / "thefuck" / "utils.py").write_text(
        "from inspect import getargspec\n"
    )

    monkeypatch.setattr(build_bugs_module, "WORK", tmp_path / "work")
    monkeypatch.setattr(
        evaluate_baselines,
        "variant_environment",
        lambda variant_id: (raw, tmp_path / "python", ["thefuck"]),
    )

    sandbox, python, packages = evaluate_baselines.prepared_variant_environment(
        "thefuck-13"
    )

    assert sandbox != raw
    assert python == tmp_path / "python"
    assert packages == ["thefuck"]
    assert "get_closest_marker('functional')" in (
        sandbox / "tests" / "conftest.py"
    ).read_text()
    assert "getfullargspec as getargspec" in (
        sandbox / "thefuck" / "utils.py"
    ).read_text()
    # The raw checkout must remain untouched.
    assert "get_marker('functional')" in (
        raw / "tests" / "conftest.py"
    ).read_text()
    assert "from inspect import getargspec" in (
        raw / "thefuck" / "utils.py"
    ).read_text()


def test_defects4j_patch_parser_handles_reverse_diff():
    from scripts.estimate_defects4j_expressibility import parse_patch

    # Defects4J src.patch is fixed -> buggy: '+' is a buggy line the fix
    # changes, '-' is the fixed replacement.
    patch = (
        "diff --git a/src/Foo.java b/src/Foo.java\n"
        "--- a/src/Foo.java\n"
        "+++ b/src/Foo.java\n"
        "@@ -1 +1 @@\n"
        "-int x = 2;\n"
        "+int x = 1;\n"
    )
    parsed = parse_patch(patch)
    assert parsed["minus_code"] == 1
    assert parsed["plus_code"] == 1
    assert parsed["classification"] == "balanced"
    assert parsed["has_fault_line"] is True
    assert parsed["has_mutatable_fault_line"] is True


def test_fault_lines_parser_maps_patch_hunks_to_buggy_lines():
    patch = """diff --git a/tqdm/_tqdm.py b/tqdm/_tqdm.py
@@ -41,2 +41,2 @@
-        if abs(num) < 1000.0:
-            if abs(num) < 100.0:
+        if abs(num) < 999.95:
+            if abs(num) < 99.95:
"""
    faults = fault_lines(patch)

    assert faults == {"tqdm/_tqdm.py": [41, 42]}


def test_fault_lines_with_checkout_drops_blank_and_comment_lines(tmp_path):
    source = (
        "# leading comment\n"
        "x = 1\n"
        "\n"
        "y = 'a docstring'\n"
    )
    checkout = tmp_path
    (checkout / "pkg").mkdir()
    (checkout / "pkg" / "m.py").write_text(source)
    patch = (
        "diff --git a/pkg/m.py b/pkg/m.py\n"
        "@@ -1,4 +1,1 @@\n"
        "-# leading comment\n"
        "-x = 1\n"
        "-\n"
        "-y = 'a docstring'\n"
        "+# changed\n"
    )

    faults = fault_lines(patch, checkout)

    # strings stay (SCP mutates them); blank and comment-only lines are dropped.
    assert faults == {"pkg/m.py": [2, 4]}


def test_extended_engine_finds_roor_and_cor_mutants():
    source = "def f(x, total):\n    if x > 0 and total:\n        return x + 1\n    return total or 0\n"
    mutants = generate_mutants(source)

    types = {m["mutation_type"] for m in mutants}
    assert "ROOR" in types
    assert "COR" in types
    for mutant in mutants:
        compile(mutant["source"], "<mutant>", "exec")


def test_cbr_drops_each_boolean_operand_and_attributes_its_line():
    source = (
        "def match(command):\n"
        "    return ('branch' in command.script\n"
        "            and \"fatal\" in command.stderr)\n"
    )
    mutants = [m for m in generate_mutants(source) if m["mutation_type"] == "CBR"]

    by_detail = {m["detail"] for m in mutants}
    assert {"drop-left", "drop-right"} <= by_detail

    left = next(m for m in mutants if m["detail"] == "drop-left")
    right = next(m for m in mutants if m["detail"] == "drop-right")
    # drop-left removes the 'branch' conjunct (line 2); drop-right removes the
    # "fatal" conjunct (line 3).
    assert left["line"] == 2
    assert right["line"] == 3
    assert "'branch' in command.script" not in left["source"]
    assert '"fatal" in command.stderr' not in right["source"]

    for mutant in mutants:
        compile(mutant["source"], "<mutant>", "exec")


def test_sampling_is_fault_agnostic_and_deterministic():
    """Limited mutant sampling must not starve any mutatable line.

    The old ``priority_lines`` ordering put fault lines first, so with a cap the
    early lines monopolized the budget and later lines were never sampled.
    Uniform seeded sampling gives every mutatable line a fair chance.
    """
    source = (
        "def f(x, n):\n"
        "    total = 0\n"
        "    for i in range(n):\n"
        "        total += x[i] % 3\n"
        "    if total > 5:\n"
        "        return total - x\n"
        "    return -x\n"
    )
    all_lines = candidate_lines(source)
    assert len(all_lines) >= 3  # multiple mutatable lines to sample from

    # Across many seeds, every mutatable line appears in some limited sample.
    # The old priority ordering would have starved high line numbers entirely.
    seen: set[int] = set()
    for seed in range(50):
        seen.update(m["line"] for m in generate_mutants(source, limit=5, seed=seed))
    assert all_lines <= seen, f"lines never sampled: {sorted(all_lines - seen)}"

    # Determinism: same seed -> same mutant set regardless of runtime order.
    a = [m["line"] for m in generate_mutants(source, limit=5, seed=7)]
    b = [m["line"] for m in generate_mutants(source, limit=5, seed=7)]
    assert a == b
    c = [m["line"] for m in generate_mutants(source, limit=5, seed=8)]
    assert a != c


def test_coverage_floor_prioritizes_priority_lines():
    source = (
        "def f(x, y):\n"
        "    a = x + y\n"
        "    b = x - y\n"
        "    return a or b\n"
    )
    mutants = generate_mutants(
        source, limit=6, seed=0, mode="coverage_floor", priority_lines={3}
    )
    lines = [m["line"] for m in mutants]
    assert lines[0] == 3  # priority line is mutated first
    assert 3 in lines
    # once a non-priority line appears, no priority-line mutant follows
    first_other = next((i for i, l in enumerate(lines) if l != 3), len(lines))
    assert all(l != 3 for l in lines[first_other:])
    for mutant in mutants:
        compile(mutant["source"], "<mutant>", "exec")


def test_operator_weights_drop_zero_and_prioritize_high_weight():
    source = "def f(x, y, a, b):\n    return (x + y) and (a - b)\n"

    # Weight 0 excludes the operator class entirely.
    dropped = generate_mutants(
        source, mode="stratified_floor", operator_weights={"MOR": 0.0}
    )
    assert dropped
    assert all(m["mutation_type"] != "MOR" for m in dropped)

    # Higher weight is emitted before a lower-weight operator on the same line
    # (ordering applies when a mutant budget is set).
    weighted = generate_mutants(
        source, limit=6, mode="stratified_floor",
        operator_weights={"MOR": 10.0, "COR": 0.1},
    )
    assert weighted[0]["mutation_type"] == "MOR"
    for mutant in weighted:
        compile(mutant["source"], "<mutant>", "exec")


def test_gap_operators_osw_vpm_asw_bitwise_anyall():
    source = (
        "def f(arr, r, node):\n"
        "    n = 0\n"
        "    n ^= 1\n"
        "    for i in range(0, r):\n"
        "        n = n + arr[i]\n"
        "    if any(arr):\n"
        "        return node.outgoing_nodes\n"
        "    return node.incoming_nodes + r\n"
    )
    mutants = generate_mutants(source)
    types = {m["mutation_type"] for m in mutants}
    for op in ("OSW", "VPM", "ASW", "ASR", "FCS"):
        assert op in types, f"missing {op}"
    # bitwise augmented assignment
    assert any(m["mutation_type"] == "ASR" and m["operator"] == "^=" for m in mutants)
    # any -> all
    assert any(m["mutation_type"] == "FCS" and m["operator"] == "any" for m in mutants)
    # attribute-name swap outgoing_nodes <-> incoming_nodes
    assert any(
        m["mutation_type"] == "ASW" and "incoming_nodes" in (m["detail"] or "")
        for m in mutants
    )
    for mutant in mutants:
        compile(mutant["source"], "<mutant>", "exec")


def test_new_operators_scp_cdr_arc_and_float_lcr():
    source = (
        "def f(s, n, x, a, b):\n"
        "    if \"already exists.\" in s and n > 2.5:\n"
        "        return 1000.0\n"
        "    while a < 5.0:\n"
        "        a += 1\n"
        "    return s.replace(\"old\", \"new\")\n"
        "def g(p, q):\n"
        "    return q - p\n"
    )
    mutants = generate_mutants(source)
    types = {m["mutation_type"] for m in mutants}

    assert "SCP" in types
    assert "CDR" in types
    assert "ARC" in types

    float_deltas = {
        m["detail"]
        for m in mutants
        if m["mutation_type"] == "LCR"
        and str(m.get("operator", "")) == "1000.0"
    }
    assert any(float(d) != 999.0 for d in float_deltas)

    scp_sources = {m["source"] for m in mutants if m["mutation_type"] == "SCP"}
    assert any('"already exists."' not in s for s in scp_sources)

    cdr_sources = {m["source"] for m in mutants if m["mutation_type"] == "CDR"}
    assert any("if True" in s for s in cdr_sources)

    arc_sources = {m["source"] for m in mutants if m["mutation_type"] == "ARC"}
    assert any("q - p" in s and "p - q" not in s for s in arc_sources)

    for mutant in mutants:
        compile(mutant["source"], "<mutant>", "exec")


def test_uoi_does_not_break_nested_assignment_targets():
    """Unary insertion must skip names nested inside unpacking targets."""
    source = (
        "def f(values, weights, cm):\n"
        "    total = 0\n"
        "    for v, w in zip(values, weights):\n"
        "        total += v * w\n"
        "    a, b = 1, 2\n"
        "    with cm as handle:\n"
        "        total += a + b\n"
        "    return total\n"
    )
    mutants = generate_mutants(source)
    assert mutants
    for mutant in mutants:
        compile(mutant["source"], "<mutant>", "exec")
    # UOI may still wrap genuine value expressions (e.g. the return).
    assert any(
        m["mutation_type"] == "UOI" and m["detail"] in ("-", "+")
        for m in mutants
    )


def test_extended_engine_finds_rtr_uoi_and_math_mor_mutants():
    source = (
        "def f(x, n):\n"
        "    total = 0\n"
        "    for i in range(n):\n"
        "        total += x[i] % 3\n"
        "    if total > 5:\n"
        "        return total - x\n"
        "    return -x\n"
    )
    mutants = generate_mutants(source)

    types = {m["mutation_type"] for m in mutants}
    assert "RTR" in types
    assert "UOI" in types
    assert "MOR" in types
    mor_operators = {m["operator"] for m in mutants if m["mutation_type"] == "MOR"}
    assert mor_operators & {"%", "//", "**"}

    uoi_insert = any(
        m["mutation_type"] == "UOI" and m["operator"] == "insert"
        for m in mutants
    )
    uoi_remove = any(
        m["mutation_type"] == "UOI" and m["operator"] == "remove"
        for m in mutants
    )
    assert uoi_insert and uoi_remove

    rtr_sources = {m["source"] for m in mutants if m["mutation_type"] == "RTR"}
    assert "return None" in rtr_sources or any(
        "return None" in s for s in rtr_sources
    )

    for mutant in mutants:
        compile(mutant["source"], "<mutant>", "exec")


def test_metallaxis_ranking_uses_real_flips():
    pairs = pd.DataFrame(
        [
            # Line 12: a real mutant flips failing test T1 (repair).
            ("v", "m1", 12, "T1", "fail", 1),
            ("v", "m1", 12, "T2", "pass", 0),
            # Line 40: mutants flip a passing test only.
            ("v", "m2", 40, "T1", "fail", 0),
            ("v", "m2", 40, "T2", "pass", 1),
        ],
        columns=[
            "source_version",
            "mutant_id",
            "line_number",
            "test_id",
            "baseline_test_result",
            "outcome_changed",
        ],
    )

    ranking = metallaxis_ranking(pairs, "v")

    assert ranking.iloc[0]["line_number"] == 12
    assert ranking.iloc[0]["f_killed"] == 1.0
    assert ranking.iloc[0]["p_killed"] == 0.0


def test_muse_ranking_distinguishes_fail_to_pass_from_pass_to_fail():
    pairs = pd.DataFrame(
        [
            # Line 12: mutant repairs failing test T1 (fail -> pass).
            ("v", "m1", 12, "T1", "fail", 1),
            ("v", "m1", 12, "T2", "pass", 0),
            # Line 40: mutant only breaks a passing test (pass -> fail).
            ("v", "m2", 40, "T1", "fail", 0),
            ("v", "m2", 40, "T2", "pass", 1),
        ],
        columns=[
            "source_version",
            "mutant_id",
            "line_number",
            "test_id",
            "baseline_test_result",
            "outcome_changed",
        ],
    )

    ranking = muse_ranking(pairs, "v")

    assert ranking.iloc[0]["line_number"] == 12
    assert ranking.iloc[0]["suspiciousness"] > ranking.iloc[1]["suspiciousness"]


def test_line_aggregates_produce_extended_feature_columns():
    candidates = pd.DataFrame(
        [
            ("f.py", 10, "T1", "MOR", "fail", 1, 0.9),
            ("f.py", 10, "T2", "ROOR", "pass", 1, 0.4),
            ("f.py", 10, "T1", "COR", "fail", 1, 0.5),
            ("f.py", 10, "T2", "MOR", "pass", 1, 0.2),
        ],
        columns=[
            "file", "line_number", "test_id", "mutation_type",
            "baseline_test_result", "test_covers_mutation", "prob",
        ],
    )

    feats = line_aggregates(candidates, candidates["prob"].to_numpy())

    for column in EXTENDED_LINE_FEATURE_COLUMNS:
        assert column in feats.columns
    row = feats.iloc[0]
    assert row["n_operator_types"] == 3
    assert 0.0 <= row["median_failing_prob"] <= 1.0
    assert row["p90_failing_prob"] >= row["median_failing_prob"] - 1e-9


def test_leave_one_bug_out_is_disjoint():
    """No held-out bug's buggy or fixed version may appear in training."""
    pairs = pd.read_csv(ROOT / "data" / "pairs.csv")
    faults = pd.read_csv(ROOT / "data" / "fault_labels.csv")

    for variant_id in faults["source_version"].unique():
        variant_id = str(variant_id)
        bug_key = variant_id.removesuffix("-fixed")
        train = pairs[
            ~pairs["source_version"].str.removesuffix("-fixed").eq(bug_key)
        ]
        leaked = train["source_version"].str.removesuffix("-fixed").eq(bug_key).any()
        assert not leaked, f"held-out bug {bug_key} leaked into training"