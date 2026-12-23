"""Utilities shared by the command-line scripts."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SCRIPTS = PROJECT_ROOT / "scripts"


def load_labeled_pairs(path: str | Path) -> pd.DataFrame:
    """Load pair rows, deriving outcome labels when raw test results exist."""
    from ml_pmt import add_outcome_change_labels

    pairs = pd.read_csv(path)
    if "outcome_changed" not in pairs:
        pairs = add_outcome_change_labels(pairs)
    return pairs


def run_script(
    script: str, *args: str, echo: bool = False
) -> subprocess.CompletedProcess[str]:
    """Run a sibling script from the project root."""
    command = [sys.executable, str(SCRIPTS / script), *args]
    return subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        check=False,
        text=True,
        capture_output=not echo,
    )


def is_expressible(variant: pd.DataFrame, fault_lines: list[tuple]) -> bool:
    """True when a fault-line mutant flips a failing baseline test."""
    if not fault_lines:
        return False
    failing = set(variant[variant["baseline_test_result"] == "fail"]["test_id"])
    flipped = variant[
        (variant["outcome_changed"] == 1) & (variant["test_id"].isin(failing))
    ]
    for fpath, line in fault_lines:
        if (
            (flipped["file"].astype(str) == str(fpath))
            & (flipped["line_number"].astype(int) == int(line))
        ).any():
            return True
    return False


def bootstrap_ci(values, n: int = 2000, seed: int = 0) -> tuple[float, float]:
    """Bootstrap 95% confidence interval for the mean."""
    arr = np.asarray(values, dtype=float)
    if arr.size == 0:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    means = arr[rng.integers(0, arr.size, size=(n, arr.size))].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))
