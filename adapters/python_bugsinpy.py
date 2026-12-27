"""Python / BugsInPy adapter for the generic corpus builder."""

from __future__ import annotations

import hashlib
import io
import os
import random
import re
import shutil
import time
import tokenize
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from execution.pytest_runner import coverage_by_test_file, run_pytest
from features.extractor import node_metadata
from mutation_engine.generator import generate_mutants

from .base import VersionContext

WORK = ROOT / "benchmarks" / "work"
BUGS_ROOT = ROOT / "benchmarks" / "BugsInPy" / "projects"

BUGS = [
    {"project": "tqdm", "bug": 1, "venv": "tqdm_1", "packages": ["tqdm"], "max_mutants": 400},
    {"project": "tqdm", "bug": 2, "venv": "tqdm_1", "packages": ["tqdm"], "max_mutants": 400},
    {"project": "tqdm", "bug": 4, "venv": "tqdm_1", "packages": ["tqdm"], "max_mutants": 400},
    {"project": "tqdm", "bug": 5, "venv": "tqdm_1", "packages": ["tqdm"], "max_mutants": 400},
    {"project": "tqdm", "bug": 6, "venv": "tqdm_1", "packages": ["tqdm"], "max_mutants": 400},
    {"project": "tqdm", "bug": 8, "venv": "tqdm_1", "packages": ["tqdm"], "max_mutants": 400},
    {"project": "tqdm", "bug": 9, "venv": "tqdm_1", "packages": ["tqdm"], "max_mutants": 400},
    {"project": "thefuck", "bug": 1, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 2, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 5, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 6, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 7, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 8, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 13, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 15, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 25, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 26, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 27, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 28, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 29, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 30, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 31, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "thefuck", "bug": 32, "venv": "thefuck_5", "packages": ["thefuck"]},
    {"project": "black", "bug": 4, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 5, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 6, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 7, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 8, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 9, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 10, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 11, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 12, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 13, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 15, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 16, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 17, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 18, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 20, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 21, "venv": "black_4", "packages": ["black", "blib2to3"]},
    {"project": "black", "bug": 23, "venv": "black_4", "packages": ["black", "blib2to3"]},
]

# Test-infrastructure patches required to run old test suites on modern pytest.
CONFTEST_PATCH = "request.node.get_marker('functional')"
CONFTEST_REPLACEMENT = "request.node.get_closest_marker('functional')"

# ``inspect.getargspec`` was removed in Python 3.11; some thefuck commits import
# it at module scope. ``getfullargspec`` exposes the same ``.args`` attribute.
GETARGSPEC_PATCH = "from inspect import getargspec"
GETARGSPEC_REPLACEMENT = "from inspect import getfullargspec as getargspec"

_STABLE_MAX_ATTEMPTS = 3

# Passing tests kept per bug (failing tests are all kept). A deterministic
# random sample is drawn from the passing pool rather than the first N in
# junitxml order, so the selection is not biased toward early test files.
_PASSING_CAP = 6

HUNK_RE = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
TARGET_RE = re.compile(r"::([\w]+)")


def _stable_seed(*parts: str) -> int:
    """Deterministic, fault-independent seed for reproducible mutant sampling."""
    digest = hashlib.sha256("::".join(parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _sample_mode() -> str:
    """Mutation-sampling mode. Stratified (one candidate per line) by default;
    override with ``MLPMT_SAMPLE_MODE=uniform`` (fault-agnostic shuffle) or
    ``MLPMT_SAMPLE_MODE=coverage_floor`` (failing-test-covered lines first) in
    the environment."""
    return os.environ.get("MLPMT_SAMPLE_MODE", "stratified_floor")


def _operator_weights() -> dict[str, float] | None:
    """Operator-class weights from ``MLPMT_OPERATOR_WEIGHTS``.

    Format: ``OP:weight,OP:weight`` (e.g.
    ``MLPMT_OPERATOR_WEIGHTS=UOI:0,ATTR:0,SCP:3,ROOR:3,COR:3,CBR:3``).
    A weight of 0 excludes the operator; higher weights get the budget first.
    Unlisted operators default to 1.0. Returns ``None`` when unset.
    """
    raw = os.environ.get("MLPMT_OPERATOR_WEIGHTS", "").strip()
    if not raw:
        return None
    weights: dict[str, float] = {}
    for part in raw.split(","):
        if ":" not in part:
            continue
        op, _, value = part.partition(":")
        try:
            weights[op.strip()] = float(value)
        except ValueError:
            continue
    return weights or None


def prepare_checkout(checkout: Path, project: str) -> None:
    """Apply any test-infra patches needed to run the suite on this pytest."""
    if project == "thefuck":
        conftest = checkout / "tests" / "conftest.py"
        if conftest.exists():
            text = conftest.read_text()
            if CONFTEST_PATCH in text:
                conftest.write_text(text.replace(CONFTEST_PATCH, CONFTEST_REPLACEMENT))
        utils = checkout / "thefuck" / "utils.py"
        if utils.exists():
            text = utils.read_text()
            if GETARGSPEC_PATCH in text:
                utils.write_text(text.replace(GETARGSPEC_PATCH, GETARGSPEC_REPLACEMENT))


def make_sandbox(checkout: Path, name: str, project: str) -> Path:
    """Copy a checkout into a disposable sandbox for in-place mutant runs.

    The source checkout is never mutated, so a killed build cannot corrupt it.
    """
    target = WORK / "_sandbox" / name
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    ignore = shutil.ignore_patterns(
        ".git",
        ".coverage",
        ".pytest_cache",
        "__pycache__",
        "*.pyc",
        "venv",
        ".venv",
    )
    shutil.copytree(
        checkout,
        target,
        ignore=ignore,
        symlinks=True,
    )
    prepare_checkout(target, project)
    return target


def read_info(bug_dir: Path) -> dict:
    info = {}
    for line in (bug_dir / "bug.info").read_text().splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            info[key.strip()] = value.strip().strip('"')
    return info


def _mutable_lines(source: str) -> set[int]:
    """Line numbers carrying a mutable token (code or string).

    Blank and comment-only lines are excluded: no operator can mutate them, so
    counting them as fault lines only inflates the unreachable set. String
    lines are *kept* because SCP mutates strings (including docstrings).
    """
    lines: set[int] = set()
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type in (
                tokenize.NAME,
                tokenize.NUMBER,
                tokenize.OP,
                tokenize.STRING,
            ):
                lines.update(range(token.start[0], token.end[0] + 1))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return lines


def fault_lines(
    patch_text: str, checkout: Path | None = None
) -> dict[str, list[int]]:
    """Map file -> buggy line numbers the fix removes or changes.

    With ``checkout`` (the buggy project root), blank and comment-only lines
    are dropped: no operator can mutate them, so they would otherwise inflate
    the unreachable fault set. Code and string lines are kept.
    """
    result: dict[str, list[int]] = {}
    current_file = None
    old_line = None
    for line in patch_text.splitlines():
        if line.startswith("diff --git"):
            match = re.match(r"diff --git a/(\S+) b/", line)
            current_file = match.group(1)
            result[current_file] = []
        elif line.startswith("@@"):
            match = HUNK_RE.match(line)
            old_line = int(match.group(1))
        elif line.startswith("-") and not line.startswith("---"):
            if current_file is not None and old_line is not None:
                result[current_file].append(old_line)
                old_line += 1
        elif line.startswith("+") and not line.startswith("+++"):
            pass
        elif line.startswith(" ") or line.startswith("\\"):
            if old_line is not None:
                old_line += 1
    if checkout is not None:
        filtered: dict[str, list[int]] = {}
        for file, lines in result.items():
            source = checkout / file
            if not source.exists():
                filtered[file] = lines
                continue
            code = _mutable_lines(
                source.read_text(encoding="utf-8", errors="replace")
            )
            kept = [line for line in lines if line in code]
            if kept:
                filtered[file] = kept
        result = filtered
    return {f: lines for f, lines in result.items() if lines}


def select_tests(
    checkout: Path,
    bug_dir: Path,
    python: Path,
    *,
    fixed_checkout: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Return concrete test nodeids and the bug-related failing subset.

    When ``fixed_checkout`` is given, a test counts as *bug-related failing*
    only if it fails on the buggy version and passes on the fixed version;
    tests that fail on both are environment/version noise and are excluded.
    Without it (diagnostic callers), every failing test is kept.

    The passing set is a deterministic random sample (not the first N in
    junitxml order), so it is not biased toward early test files.

    ``test_file`` may be semicolon-separated (a test module plus data files);
    only non-``/data/`` ``.py`` modules are run.
    """
    info = read_info(bug_dir)
    test_modules = _test_modules(info["test_file"])
    if not test_modules:
        raise RuntimeError(f"No test module in test_file for {bug_dir}")

    buggy: dict[str, str] = {}
    for module in test_modules:
        buggy.update(run_pytest(checkout, [module], python))
    if "_suite_error" in buggy:
        raise RuntimeError(f"Test collection failed for {checkout}")

    fixed: dict[str, str] = {}
    if fixed_checkout is not None:
        for module in test_modules:
            fixed.update(run_pytest(fixed_checkout, [module], python))

    def _passes_on_fixed(test_id: str) -> bool:
        return fixed_checkout is None or fixed.get(test_id) == "pass"

    failing = [
        test_id
        for test_id, result in buggy.items()
        if result == "fail" and _passes_on_fixed(test_id)
    ]
    if not failing:
        raise RuntimeError(f"No bug-related failing test on {checkout}")

    passing = [
        test_id
        for test_id, result in buggy.items()
        if result == "pass" and _passes_on_fixed(test_id)
    ]
    rng = random.Random(_stable_seed("passing", str(bug_dir)))
    chosen = rng.sample(sorted(passing), min(_PASSING_CAP, len(passing)))
    selected = failing + chosen

    # Validate the combined nodeid list actually collects. A bug's module can
    # collect as a whole while *some individual nodeids* (often module-level
    # targets like ``tests.python2``) error when run in a selected list,
    # which turns every mutant run into ``_suite_error`` and loses the bug
    # entirely. Trim non-collectable members (prefer keeping failing ones).
    selected = _collectable_subset(checkout, selected, python)
    keep_failing = [tid for tid in failing if tid in set(selected)]
    if not keep_failing:
        raise RuntimeError(f"No collectable failing test on {checkout}")
    return selected, keep_failing


def _collectable_subset(
    checkout: Path, test_ids: list[str], python: Path
) -> list[str]:
    """Return a subset of ``test_ids`` that pytest can collect together.

    Runs the full list; on ``_suite_error`` retries by removing candidate
    members until the list collects. Failing tests are checked first (kept);
    if none are individually collectable, use the best-effort module set.
    """
    if not test_ids:
        return []
    run_once = run_pytest(checkout, test_ids, python)
    if "_suite_error" not in run_once:
        return test_ids

    # Try each member alone to find the collective-error trigger.
    collectable = []
    for tid in set(test_ids):
        solo = run_pytest(checkout, [tid], python)
        if "_suite_error" not in solo:
            collectable.append(tid)
    if not collectable:
        # Fall back to re-collecting the module list (already known okay).
        return list(dict.fromkeys(test_ids))
    # Greedy: add back members until something breaks, keep the largest
    # prefix that still collects (deterministic order).
    chosen: list[str] = []
    for tid in test_ids:
        if tid not in collectable:
            continue
        trial = chosen + [tid]
        res = run_pytest(checkout, trial, python)
        if "_suite_error" in res:
            break
        chosen = trial
    return chosen or (collectable[:1] if collectable else [])


def _test_modules(test_file: str) -> list[str]:
    """Return the test modules from a possibly semicolon-separated test_file."""
    return [
        part.strip()
        for part in test_file.split(";")
        if part.strip().endswith(".py") and "/data/" not in part
    ]


def matches(test_id: str, target: str) -> bool:
    """True when a nodeid corresponds to a (possibly parametrized) target."""
    return (
        test_id == target
        or test_id.endswith("::" + target)
        or test_id.startswith(target + "[")
    )


def target_tests(run_test_sh: str, test_file: str) -> list[str]:
    """Extract target test names from pytest or unittest run commands."""
    targets = []
    for line in run_test_sh.splitlines():
        if "::" in line:
            name = TARGET_RE.search(line)
            if name:
                targets.append(f"{test_file}::{name.group(1)}")
        elif "unittest" in line:
            identifiers = re.findall(r"[A-Za-z_]\w*", line)
            if identifiers:
                targets.append(identifiers[-1])
    return targets


def _clean_sandbox_state(checkout: Path) -> None:
    """Remove per-run state so it cannot accumulate across mutants."""
    import shutil as _shutil

    for pattern in (".thefuck", ".coverage", ".pytest_cache", "__pycache__"):
        for match in checkout.glob(pattern):
            if match.is_dir():
                _shutil.rmtree(match, ignore_errors=True)
            else:
                match.unlink(missing_ok=True)
    for match in checkout.rglob("*.pyc"):
        match.unlink(missing_ok=True)


def _stable_results(
    checkout: Path,
    tests: list[str],
    python: Path,
    max_attempts: int = _STABLE_MAX_ATTEMPTS,
) -> tuple[dict[str, str], int]:
    """Run a mutant's tests until two runs agree; drop per-test flakiness.

    Returns ``(outcomes, attempts_used)`` where ``outcomes`` contains only the
    tests whose result is stable across runs (tests that keep disagreeing are
    omitted), and ``attempts_used`` is the number of pytest runs performed
    (``max_attempts`` if the mutant never produced two consecutive identical
    runs and fell through to vote-tallying).
    """
    attempts = []
    for _ in range(max_attempts):
        result = run_pytest(checkout, tests, python)
        attempts.append(result)
        if len(attempts) >= 2 and attempts[-1] == attempts[-2]:
            return result, len(attempts)
    stable = {}
    for test_id in tests:
        votes = Counter(attempt.get(test_id) for attempt in attempts)
        outcome, count = votes.most_common(1)[0]
        if count >= 2:
            stable[test_id] = outcome
    return stable, len(attempts)


def version_pairs(
    checkout: Path,
    relative_file: str,
    *,
    tests: list[str],
    python: Path,
    source_packages: list[str],
    max_mutants: int,
    version_name: str,
    baseline_results: dict[str, str],
) -> tuple[list[dict], int, int]:
    """Run all selected mutants of one file and label every test–mutant pair.

    ``baseline_results`` is computed once per source version by the caller and
    reused for every fault file, so a flaky baseline cannot disagree across the
    files a multi-file bug spans.

    Returns ``(rows, flaky_cells, ceiling_hits)`` where ``ceiling_hits`` counts
    mutants whose stability check ran the full ``max_attempts`` because two
    consecutive runs never agreed.
    """
    path = checkout / relative_file
    original = path.read_text()

    per_file_coverage = coverage_by_test_file(
        checkout,
        tests,
        python,
        source_packages=source_packages,
    )
    for _attempt in range(2):
        if per_file_coverage:
            break
        time.sleep(10)
        per_file_coverage = coverage_by_test_file(
            checkout,
            tests,
            python,
            source_packages=source_packages,
        )
    coverage = {
        test_id: set().union(*(lines.values() if lines else []))
        for test_id, lines in per_file_coverage.items()
    }

    # Coverage-guided sampling: when enabled, spend the mutant budget on lines
    # covered by at least one failing test first (where a fault can actually be
    # localized), then the rest of the file. Uses the same failing-test coverage
    # SBFL uses, so it leaks no fault-label information.
    mode = _sample_mode()
    priority_lines: set[int] | None = None
    if mode == "coverage_floor":
        failing_tests = [t for t in tests if baseline_results.get(t) == "fail"]
        priority_lines = set()
        for test_id in failing_tests:
            for file_path, lines in per_file_coverage.get(test_id, {}).items():
                if file_path.endswith(relative_file):
                    priority_lines.update(lines)

    # Fault-agnostic sampling: a seed fixed per (version, file) keeps the
    # retained mutant set deterministic and independent of fault locations.
    # Stratified mode spreads the budget one-candidate-per-line, giving
    # deterministic coverage of all lines the budget reaches.
    mutants = generate_mutants(
        original,
        limit=max_mutants,
        seed=_stable_seed(version_name, relative_file),
        mode=mode,
        priority_lines=priority_lines,
        operator_weights=_operator_weights(),
    )
    print(
        f"  [{version_name}::{relative_file}] {len(mutants)} mutants | "
        f"{len(tests)} tests | cap {max_mutants}",
        flush=True,
    )

    rows: list[dict] = []
    flaky_cells = 0
    ceiling_hits = 0
    for index, mutant in enumerate(mutants):
        path.write_text(mutant["source"])
        try:
            mutant_results, attempts_used = _stable_results(checkout, tests, python)
        finally:
            path.write_text(original)
            _clean_sandbox_state(checkout)
        if attempts_used >= _STABLE_MAX_ATTEMPTS:
            ceiling_hits += 1
        flaky_cells += sum(
            1 for test_id in tests if test_id not in mutant_results
        )
        if (index + 1) % 25 == 0 or index + 1 == len(mutants):
            print(
                f"  [{version_name}::{relative_file}] {index + 1}/{len(mutants)} "
                f"mutants | rows so far {len(rows)} | flaky {flaky_cells}",
                flush=True,
            )
        metadata = node_metadata(
            original,
            mutant["line"],
            mutant["mutation_type"],
            mutant["detail"],
        )
        for test_id in tests:
            if test_id not in mutant_results:
                continue
            baseline_result = baseline_results.get(test_id, "fail")
            mutant_result = mutant_results[test_id]
            rows.append(
                {
                    "source_version": version_name,
                    "mutant_id": f"{version_name}::{relative_file}::{mutant['mutant_id']}",
                    "line_number": mutant["line"],
                    "file": relative_file,
                    "test_id": test_id,
                    "mutation_type": mutant["mutation_type"],
                    "mutated_operator": mutant["operator"],
                    "replacement_operator": mutant["detail"],
                    "ast_depth": metadata["ast_depth"],
                    "parent_node_type": metadata["parent_node_type"],
                    "test_covers_mutation": int(
                        mutant["line"] in coverage.get(test_id, set())
                    ),
                    "baseline_test_result": baseline_result,
                    "outcome_changed": int(mutant_result != baseline_result),
                }
            )
    return rows, flaky_cells, ceiling_hits


class BugsInPyAdapter:
    """Python/BugsInPy implementation of :class:`adapters.base.BenchmarkAdapter`."""

    name = "python-bugsinpy"
    work_dir = WORK

    def bugs(self) -> list[dict]:
        return BUGS

    def sampling_mode(self) -> str:
        return _sample_mode()

    def clear_checkpoints(self) -> Path:
        cache = WORK / "_checkpoints" / self.sampling_mode()
        if cache.exists():
            shutil.rmtree(cache)
        return cache

    def max_mutants(self, spec: dict) -> int:
        return spec.get("max_mutants", 300)

    def bug_dir(self, spec: dict) -> Path:
        return BUGS_ROOT / spec["project"] / "bugs" / str(spec["bug"])

    def checkout_path(self, spec: dict, is_fixed: bool) -> Path:
        suffix = "_fixed" if is_fixed else ""
        return (
            WORK / f"{spec['project']}_{spec['bug']}{suffix}" / spec["project"]
        )

    def version_name(self, spec: dict, is_fixed: bool) -> str:
        return f"{spec['project']}-{spec['bug']}" + (
            "-fixed" if is_fixed else ""
        )

    def python_path(self, spec: dict) -> Path:
        return WORK / spec["venv"] / "venv" / "bin" / "python"

    def task_name(
        self, spec: dict, is_fixed: bool, task_index: int
    ) -> str:
        return (
            f"{spec['project']}_{spec['bug']}_{'f' if is_fixed else 'b'}_"
            f"{task_index}"
        )

    def checkpoint_path(
        self, spec: dict, is_fixed: bool, task_index: int
    ) -> Path:
        return (
            WORK
            / "_checkpoints"
            / self.sampling_mode()
            / f"{self.task_name(spec, is_fixed, task_index)}.pkl"
        )

    def make_version_sandbox(
        self, spec: dict, is_fixed: bool, task_index: int
    ) -> Path:
        name = self.task_name(spec, is_fixed, task_index)
        return make_sandbox(
            self.checkout_path(spec, is_fixed), name, spec["project"]
        )

    def prepare_selection(
        self, spec: dict
    ) -> tuple[Path, Path]:
        project = spec["project"]
        bug = spec["bug"]
        checkout = self.checkout_path(spec, False)
        sandbox = make_sandbox(checkout, f"{project}_{bug}_select", project)
        fixed_sandbox = make_sandbox(
            self.checkout_path(spec, True),
            f"{project}_{bug}_select_fixed",
            project,
        )
        return sandbox, fixed_sandbox

    def select_tests(
        self,
        spec: dict,
        sandbox: Path,
        fixed_sandbox: Path,
    ) -> tuple[list[str], list[str]]:
        return select_tests(
            sandbox,
            self.bug_dir(spec),
            self.python_path(spec),
            fixed_checkout=fixed_sandbox,
        )

    def fault_lines(
        self, spec: dict, checkout: Path
    ) -> dict[str, list[int]]:
        patch = (self.bug_dir(spec) / "bug_patch.txt").read_text()
        return fault_lines(patch, checkout)

    def baseline(
        self, sandbox: Path, spec: dict, tests: list[str]
    ) -> dict[str, str]:
        return run_pytest(sandbox, tests, self.python_path(spec))

    def run_mutants(
        self,
        context: VersionContext,
        relative_file: str,
        max_mutants: int,
    ) -> tuple[list[dict], int, int]:
        return version_pairs(
            context.sandbox,
            relative_file,
            tests=context.tests,
            python=self.python_path(context.spec),
            source_packages=context.spec["packages"],
            max_mutants=max_mutants,
            version_name=context.version_name,
            baseline_results=context.baseline_results,
        )
