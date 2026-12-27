"""Adapter protocol shared by language/benchmark implementations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class VersionContext:
    """Everything an adapter needs to evaluate one source version."""

    spec: dict[str, Any]
    is_fixed: bool
    version_name: str
    sandbox: Path
    bug_dir: Path
    tests: list[str]
    baseline_results: dict[str, str]


class BenchmarkAdapter(Protocol):
    """Language/benchmark-specific hooks used by the generic corpus builder.

    Implementations must be picklable (no un-picklable state) so the generic
    builder can run version tasks in a process pool.
    """

    name: str
    work_dir: Path

    def bugs(self) -> list[dict[str, Any]]:
        """Return the bug specs to build."""

    def sampling_mode(self) -> str:
        """Return the active mutation-sampling mode (names the checkpoint dir)."""

    def clear_checkpoints(self) -> Path:
        """Delete cached checkpoints for the active mode; return the cache path."""

    def max_mutants(self, spec: dict[str, Any]) -> int:
        """Per-file mutant budget for a bug spec."""

    def bug_dir(self, spec: dict[str, Any]) -> Path:
        """Benchmark metadata directory for a bug."""

    def checkout_path(self, spec: dict[str, Any], is_fixed: bool) -> Path:
        """Checked-out project root for the buggy or fixed version."""

    def version_name(self, spec: dict[str, Any], is_fixed: bool) -> str:
        """Pair-CSV ``source_version`` identifier (e.g. ``tqdm-1`` / ``-fixed``)."""

    def checkpoint_path(
        self, spec: dict[str, Any], is_fixed: bool, task_index: int
    ) -> Path:
        """Per-version checkpoint file path."""

    def make_version_sandbox(
        self, spec: dict[str, Any], is_fixed: bool, task_index: int
    ) -> Path:
        """Create the disposable sandbox used to run this version's mutants."""

    def prepare_selection(
        self, spec: dict[str, Any]
    ) -> tuple[Path, Path]:
        """Return ``(sandbox, fixed_sandbox)`` for test selection."""

    def select_tests(
        self,
        spec: dict[str, Any],
        sandbox: Path,
        fixed_sandbox: Path,
    ) -> tuple[list[str], list[str]]:
        """Return ``(selected_tests, bug_related_failing_tests)``."""

    def fault_lines(
        self, spec: dict[str, Any], checkout: Path
    ) -> dict[str, list[int]]:
        """Return ``{relative_file: [buggy_line_numbers]}`` for the fix."""

    def baseline(
        self,
        sandbox: Path,
        spec: dict[str, Any],
        tests: list[str],
    ) -> dict[str, str]:
        """Return ``{test_id: 'pass'|'fail'}`` (or ``_suite_error``) for sandbox."""

    def run_mutants(
        self,
        context: VersionContext,
        relative_file: str,
        max_mutants: int,
    ) -> tuple[list[dict], int, int]:
        """Mutate one file and return ``(rows, flaky_cells, ceiling_hits)``.

        Rows must follow the corpus pair schema: ``source_version``,
        ``mutant_id``, ``line_number``, ``file``, ``test_id``,
        ``mutation_type``, ``mutated_operator``, ``replacement_operator``,
        ``ast_depth``, ``parent_node_type``, ``test_covers_mutation``,
        ``baseline_test_result``, ``outcome_changed``.
        """
