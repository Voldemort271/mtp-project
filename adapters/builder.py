"""Generic corpus builder driven by a :class:`BenchmarkAdapter`."""

from __future__ import annotations

import pickle
import time
from pathlib import Path

import pandas as pd

from .base import BenchmarkAdapter, VersionContext


def _version_task(
    adapter: BenchmarkAdapter,
    spec: dict,
    tests: list[str],
    is_fixed: bool,
    task_index: int,
):
    """Build one source version's rows in its own sandbox (a parallel unit).

    Results are checkpointed per task (keyed by sampling mode) so a crash or
    restart resumes completed versions instead of redoing a multi-hour build.
    """
    checkpoint = adapter.checkpoint_path(spec, is_fixed, task_index)
    if checkpoint.exists():
        with checkpoint.open("rb") as handle:
            return pickle.load(handle)

    version_name = adapter.version_name(spec, is_fixed)
    sandbox = adapter.make_version_sandbox(spec, is_fixed, task_index)
    faults = adapter.fault_lines(spec, adapter.checkout_path(spec, False))

    # Baseline once per version (not per fault file). A transient failure under
    # heavy parallel load is retried so one load spike cannot kill the build.
    baseline_results = adapter.baseline(sandbox, spec, tests)
    for _attempt in range(2):
        if "_suite_error" not in baseline_results:
            break
        time.sleep(10)
        baseline_results = adapter.baseline(sandbox, spec, tests)
    if "_suite_error" in baseline_results:
        raise RuntimeError(
            f"[{version_name}] baseline test collection failed; tests={len(tests)}"
        )

    context = VersionContext(
        spec=spec,
        is_fixed=is_fixed,
        version_name=version_name,
        sandbox=sandbox,
        bug_dir=adapter.bug_dir(spec),
        tests=tests,
        baseline_results=baseline_results,
    )
    rows: list[dict] = []
    fault_rows: list[dict] = []
    flaky = 0
    ceiling_hits = 0
    for relative_file, lines in faults.items():
        version_rows, version_flaky, version_ceiling = adapter.run_mutants(
            context, relative_file, adapter.max_mutants(spec)
        )
        rows.extend(version_rows)
        flaky += version_flaky
        ceiling_hits += version_ceiling
        if not is_fixed:
            fault_rows.extend(
                {
                    "source_version": version_name,
                    "file": relative_file,
                    "fault_line": line,
                }
                for line in lines
            )
    result = (rows, fault_rows, flaky, ceiling_hits)
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    tmp = checkpoint.with_suffix(".pkl.tmp")
    with tmp.open("wb") as handle:
        pickle.dump(result, handle)
    tmp.replace(checkpoint)
    return result


def build_corpus(
    adapter: BenchmarkAdapter,
    out_dir: Path,
    bugs: list[dict] | None = None,
    *,
    workers: int = 1,
    root: Path | None = None,
) -> dict:
    """Build pairs/fault-label CSVs for ``adapter``'s benchmark."""
    rows: list[dict] = []
    fault_rows: list[dict] = []
    total_flaky = 0
    total_ceiling = 0

    tasks: list[tuple] = []
    for spec in bugs if bugs is not None else adapter.bugs():
        project = spec.get("project", spec.get("project_id", "?"))
        bug = spec.get("bug", spec.get("bug_id", "?"))
        try:
            sandbox, fixed_sandbox = adapter.prepare_selection(spec)
            tests, failing = adapter.select_tests(
                spec, sandbox, fixed_sandbox
            )
        except RuntimeError as exc:
            print(f"  SKIP {project}-{bug}: {exc}", flush=True)
            continue
        faults = adapter.fault_lines(
            spec, adapter.checkout_path(spec, False)
        )
        print(
            f"  {project} bug {bug}: {len(tests)} tests "
            f"({len(failing)} failing: {[t.rsplit('::', 1)[-1] for t in failing]}), "
            f"fault files {list(faults)}"
        )
        tasks.append((spec, tests, False, len(tasks)))
        tasks.append((spec, tests, True, len(tasks)))

    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(_version_task, adapter, *task)
                for task in tasks
            ]
            t_start = time.monotonic()
            for done, future in enumerate(futures, 1):
                version_rows, version_faults, flaky, ceiling = future.result()
                rows.extend(version_rows)
                fault_rows.extend(version_faults)
                total_flaky += flaky
                total_ceiling += ceiling
                print(
                    f"[corpus] {done}/{len(tasks)} tasks done | "
                    f"rows so far {len(rows)} | "
                    f"{time.monotonic() - t_start:.0f}s elapsed",
                    flush=True,
                )
    else:
        t_start = time.monotonic()
        for done, task in enumerate(tasks, 1):
            version_rows, version_faults, flaky, ceiling = _version_task(
                adapter, *task
            )
            rows.extend(version_rows)
            fault_rows.extend(version_faults)
            total_flaky += flaky
            total_ceiling += ceiling
            print(
                f"[corpus] {done}/{len(tasks)} tasks done | "
                f"rows so far {len(rows)} | "
                f"{time.monotonic() - t_start:.0f}s elapsed",
                flush=True,
            )

    if total_flaky:
        print(f"Dropped {total_flaky} flaky (mutant, test) cells.")
    if total_ceiling:
        print(
            f"{total_ceiling} mutants hit the "
            f"stability ceiling (no two consecutive runs agreed)."
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    pairs = pd.DataFrame(rows)
    pairs.to_csv(out_dir / "pairs.csv", index=False)
    faults_df = pd.DataFrame(fault_rows)
    faults_df.to_csv(out_dir / "fault_labels.csv", index=False)
    coverage_path = None
    sidecar = getattr(adapter, "write_coverage_sidecar", None)
    if callable(sidecar):
        coverage_path = sidecar(out_dir, tasks)
    summary = {
        "pairs_path": str(out_dir / "pairs.csv"),
        "faults_path": str(out_dir / "fault_labels.csv"),
        "num_rows": len(pairs),
        "num_variants": (
            len(pairs["source_version"].unique()) if len(pairs) else 0
        ),
        "num_faults": len(faults_df),
    }
    if coverage_path is not None:
        summary["coverage_path"] = str(coverage_path)
    return summary
