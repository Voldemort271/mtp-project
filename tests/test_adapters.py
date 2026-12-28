"""Tests for the language/benchmark adapter boundary."""

from pathlib import Path

import pandas as pd

from adapters.builder import build_corpus
from adapters.python_bugsinpy import BugsInPyAdapter, BUGS, WORK


class FakeAdapter:
    """Minimal in-memory adapter exercising the generic builder."""

    name = "fake"
    work_dir: Path

    def __init__(self, work_dir: Path) -> None:
        self.work_dir = work_dir
        self.mode = "stratified_floor"

    def bugs(self):
        return [{"project": "Demo", "bug": 1}]

    def sampling_mode(self):
        return self.mode

    def clear_checkpoints(self):
        cache = self.work_dir / "_checkpoints" / self.mode
        return cache

    def max_mutants(self, spec):
        return 2

    def bug_dir(self, spec):
        return self.work_dir / "bugs" / "1"

    def checkout_path(self, spec, is_fixed):
        return self.work_dir / ("fixed" if is_fixed else "buggy")

    def version_name(self, spec, is_fixed):
        return "demo-1" + ("-fixed" if is_fixed else "")

    def checkpoint_path(self, spec, is_fixed, task_index):
        flag = "f" if is_fixed else "b"
        return (
            self.work_dir
            / "_checkpoints"
            / self.mode
            / f"demo_1_{flag}_{task_index}.pkl"
        )

    def make_version_sandbox(self, spec, is_fixed, task_index):
        return self.work_dir / "sandbox" / f"{task_index}"

    def prepare_selection(self, spec):
        return self.work_dir / "sel", self.work_dir / "sel_fixed"

    def select_tests(self, spec, sandbox, fixed_sandbox):
        return ["t::failing"], ["t::failing"]

    def fault_lines(self, spec, checkout):
        return {"a.txt": [3]}

    def baseline(self, sandbox, spec, tests):
        return {"t::failing": "fail"}

    def run_mutants(self, context, relative_file, max_mutants):
        row = {
            "source_version": context.version_name,
            "mutant_id": f"{context.version_name}::a.txt::m1",
            "line_number": 3,
            "file": relative_file,
            "test_id": context.tests[0],
            "mutation_type": "MOR",
            "mutated_operator": "+",
            "replacement_operator": "-",
            "ast_depth": 1,
            "parent_node_type": "Return",
            "test_covers_mutation": 1,
            "baseline_test_result": context.baseline_results["t::failing"],
            "outcome_changed": 0,
        }
        return [row], 0, 0


def test_generic_builder_uses_adapter_and_checkpoints(tmp_path):
    adapter = FakeAdapter(tmp_path)

    summary = build_corpus(adapter, out_dir=tmp_path / "out", workers=1)

    pairs = pd.read_csv(summary["pairs_path"])
    faults = pd.read_csv(summary["faults_path"])
    assert summary["num_rows"] == 2
    assert set(pairs["source_version"]) == {"demo-1", "demo-1-fixed"}
    assert faults.to_dict("records") == [
        {"source_version": "demo-1", "file": "a.txt", "fault_line": 3}
    ]
    assert (tmp_path / "_checkpoints" / "stratified_floor" / "demo_1_b_0.pkl").exists()
    assert (tmp_path / "_checkpoints" / "stratified_floor" / "demo_1_f_1.pkl").exists()

    # Re-running reads checkpoints instead of calling run_mutants again.
    def fail(*args, **kwargs):  # pragma: no cover - should not be called
        raise AssertionError("run_mutants called despite checkpoint")

    adapter.run_mutants = fail
    again = build_corpus(adapter, out_dir=tmp_path / "out2", workers=1)
    assert again["num_rows"] == summary["num_rows"]


def test_bugsinpy_adapter_preserves_checkpoint_layout_and_specs():
    adapter = BugsInPyAdapter()
    spec = BUGS[0]

    assert adapter.bugs() is BUGS
    assert adapter.version_name(spec, False) == "tqdm-1"
    assert adapter.version_name(spec, True) == "tqdm-1-fixed"
    assert adapter.checkpoint_path(spec, False, 0) == (
        WORK / "_checkpoints" / adapter.sampling_mode() / "tqdm_1_b_0.pkl"
    )
    assert adapter.checkout_path(spec, False) == WORK / "tqdm_1" / "tqdm"


def test_java_fault_lines_follow_buggy_lines_and_insertion_rule():
    from adapters.java_defects4j import (
        _java_mutable_lines,
        fault_lines_between,
    )

    buggy = (
        "class A {\n"
        "    // comment\n"
        "    boolean eq(Object a, Object b) {\n"
        "        if (a == null || b == null) {\n"
        "            return false;\n"
        "        }\n"
        "        return a.equals(b);\n"
        "    }\n"
        "}\n"
    )
    fixed = buggy.replace(
        "        return a.equals(b);\n",
        "        if (a instanceof String && b instanceof String) {\n"
        "            return a.equals(b);\n"
        "        }\n"
        "        return false;\n",
    )

    mutable = _java_mutable_lines(buggy)
    assert 2 not in mutable  # comment line
    assert 8 not in mutable  # brace-only line
    # Pure insertion in the fix marks the following buggy statement.
    assert fault_lines_between(buggy, fixed) == [7]

    fixed_replace = buggy.replace("a == null", "a != null")
    assert fault_lines_between(buggy, fixed_replace) == [4]


def test_java_sbfl_from_coverage_sidecar_ranking():
    from scripts.evaluate_java import sbfl_from_coverage

    coverage = pd.DataFrame(
        [
            {"source_version": "Bug-1", "test_id": "T::fail", "file": "src/A.java", "line_number": 10},
            {"source_version": "Bug-1", "test_id": "T::pass", "file": "src/A.java", "line_number": 10},
            {"source_version": "Bug-1", "test_id": "T::fail", "file": "src/A.java", "line_number": 20},
            {"source_version": "Bug-1", "test_id": "T::fail", "file": "src/B.java", "line_number": 1},
        ]
    )
    baseline = {"T::fail": "fail", "T::pass": "pass"}

    rankings, spectrum = sbfl_from_coverage(
        coverage, "Bug-1", ["src/A.java"], baseline
    )

    assert set(spectrum["line_number"]) == {10, 20}
    # line 20 is covered only by the failing test -> rank 1
    assert rankings["ochiai"].iloc[0]["line_number"] == 20
    assert rankings["ochiai"].iloc[0]["suspiciousness"] == 1.0
    assert rankings["tarantula"].iloc[0]["line_number"] == 20


def test_java_mutant_sampling_keeps_one_mutant_per_candidate_line():
    from adapters.java_defects4j import JavaDefects4JAdapter

    adapter = JavaDefects4JAdapter(bugs=[{"project": "Lang", "bug": 1}])
    mutants = [
        {
            "mutant_no": line * 10 + variant,
            "line_number": line,
            "mutation_type": "LVR",
            "mutated_operator": "0",
            "replacement_operator": "POS",
        }
        for line in range(1, 401)
        for variant in range(2)
    ]

    floor_only = adapter._select_mutants(mutants, "Bug-1", "A.java", 100)
    assert len(floor_only) == 400
    assert {mutant["line_number"] for mutant in floor_only} == set(range(1, 401))

    deepened = adapter._select_mutants(mutants, "Bug-1", "A.java", 450)
    assert len(deepened) == 450
    assert {mutant["line_number"] for mutant in deepened} == set(range(1, 401))


def test_java_cleanup_removes_temp_workspace_but_keeps_caches(tmp_path):
    from adapters.java_defects4j import JavaDefects4JAdapter

    adapter = JavaDefects4JAdapter(bugs=[{"project": "Lang", "bug": 1}])
    adapter.work_dir = tmp_path
    (tmp_path / "sandboxes" / "bug_b_0").mkdir(parents=True)
    (tmp_path / "sandboxes" / "bug_b_0" / "file.txt").write_text("x" * 100)
    (tmp_path / "checkouts" / "bug").mkdir(parents=True)
    (tmp_path / "checkouts" / "bug" / "file.txt").write_text("y" * 100)
    (tmp_path / "_checkpoints" / "mode").mkdir(parents=True)
    (tmp_path / "_checkpoints" / "mode" / "c.pkl").write_text("keep")
    (tmp_path / "_coverage_cache").mkdir(parents=True)
    (tmp_path / "_coverage_cache" / "c.json").write_text("keep")

    freed = adapter.cleanup_temp_workspace()

    assert freed >= 200
    assert not (tmp_path / "sandboxes").exists()
    assert not (tmp_path / "checkouts").exists()
    assert (tmp_path / "_checkpoints" / "mode" / "c.pkl").exists()
    assert (tmp_path / "_coverage_cache" / "c.json").exists()


def test_java_coverage_sidecar_writes_persisted_rows(tmp_path):
    from adapters.java_defects4j import JavaDefects4JAdapter

    adapter = JavaDefects4JAdapter(bugs=[{"project": "Lang", "bug": 1}])
    adapter.work_dir = tmp_path
    spec = adapter.bugs()[0]
    cache = adapter._coverage_cache_path(spec, False)
    cache.parent.mkdir(parents=True)
    cache.write_text(
        '{"T::a": {"src/A.java": [1, 2]}, "T::b": {"src/A.java": [2]}}'
    )
    out = tmp_path / "out"

    path = adapter.write_coverage_sidecar(out, [(spec, ["T::a", "T::b"], False, 0)])

    coverage = pd.read_csv(path)
    assert coverage.to_dict("records") == [
        {"source_version": "Lang-1", "test_id": "T::a", "file": "src/A.java", "line_number": 1},
        {"source_version": "Lang-1", "test_id": "T::a", "file": "src/A.java", "line_number": 2},
        {"source_version": "Lang-1", "test_id": "T::b", "file": "src/A.java", "line_number": 2},
    ]
