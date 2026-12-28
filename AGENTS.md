# AGENTS.md — ML-PMT working conventions

## Commands & recipes
- Entry point: `uv run python scripts/mlpmt.py <mode> [args]`
  (modes: `setup`, `build`, `build-quixbugs`, `status`, `train`, `evaluate`,
  `evaluate-quixbugs`, `pairs`, `baselines`, `benchmark`, `diffuse`,
  `experiments`, `omission`, `d4j-estimate`, `java-spike`, `evaluate-java`,
  `compare`, `run-all`, `localize`, `demo`, `test`).
- Prereqs: `uv sync`. One-time `mlpmt.py setup` provisions the BugsInPy
  environment; `build-quixbugs`, `diffuse`, `demo` and `test` need no benchmark
  environment.
- Recipes:
  - `uv run python scripts/mlpmt.py build --workers 8`  (checkpointed; re-run resumes)
  - `uv run python scripts/mlpmt.py evaluate [--scoring two-stage]`
  - `uv run python scripts/mlpmt.py evaluate-quixbugs`
  - `uv run python scripts/mlpmt.py experiments --corpus bugsinpy|quixbugs`
  - `uv run python scripts/mlpmt.py run-all`
  - `uv run python scripts/mlpmt.py status`
- Worker sizing: 16 GB machine → 4–6 workers; 64 GB → ~16–24.
- Tests: `PYTHONPATH=. uv run pytest -q` (29 tests).

## Data & repo map
- **Tracked corpora:** `data/pairs.csv`, `data/fault_labels.csv` (BugsInPy:
  39 bugs, 263 fault lines, 10/39 expressible). Changes are data changes —
  report counts.
- **Regenerated / ignored:** `data/quixbugs/` (untracked → `build-quixbugs`),
  `benchmarks/`, `artifacts/`, `artifacts/logs/`.
- **Checkpoints:** `benchmarks/work/_checkpoints/<sample_mode>/` — re-running
  `build` resumes; `--fresh` discards them (can lose hours of work).
- **Sandboxes:** `benchmarks/work/_sandbox/`.
- Long builds: set `TMPDIR=$PWD/benchmarks/work/_tmp` (`tempfile` respects it;
  avoids small `/tmp`).

## Reporting & metrics honesty
- Terms: **expressible** = a fault-line mutant flips a failing test
  (`scripts._common.is_expressible`).
- Always report **overall + expressible subset + bootstrap 95% CIs**
  (`scripts._common.bootstrap_ci`); `n_expr` is 10/13 — treat overlapping CIs as
  inconclusive.
- Record each experiment (result table, command, log path) in
  `docs/RESULTS_HISTORY.md` (P2.x), update its status board and
  `docs/CHANGELOG.md`; current plan is `docs/NEXT_2_WEEKS.md`.
- `docs/part1/` is archived / read-only.
- QuixBugs build is build-sensitive (~0.6% flaky rows → ML-PMT 0.353–0.443);
  report ranges.

## Coding conventions
- Shared helpers live in `scripts/_common.py` (`run_script`, `is_expressible`,
  `bootstrap_ci`, `load_labeled_pairs`, `PROJECT_ROOT`); don't re-implement.
- Register new user-facing scripts in `scripts/mlpmt.py` (single entry point).
- After refactors, re-run tests and re-verify key numbers:
  `evaluate` MRR 0.305, `evaluate-quixbugs`, pairs AUC 0.828 / AP 0.474;
  BugsInPy baselines SBFL 0.452–0.454, MBFL-real (Metallaxis) 0.274, MUSE 0.254.
- Sampling knobs: `MLPMT_SAMPLE_MODE` (`stratified_floor` default, `uniform`,
  `coverage_floor`); `MLPMT_OPERATOR_WEIGHTS` (e.g. `SCP:3,ROOR:3`; weight 0
  drops an operator).
- Keep the corpus schema stable; the BugsInPy corpus uses a 19-operator subset
  (the engine exposes 23 families).

## Guardrails & ask-first
- **Proven dead ends** (do not repeat without new evidence): adding token
  operators (10→8/39), operator weighting (MRR 0.303), corpus expansion within
  these 3 projects (+1 expressible; ML-PMT expr 0.535→0.447).
- **Ask before:** full corpus rebuilds, `--fresh`, deleting/changing corpora or
  the Part-1 archive, multi-hour/cloud/GPU jobs, and git commits/pushes (commit
  only when asked).
- Do not run heavy Java/Defects4J builds on the laptop; use cloud or the
  university machine once the Java port exists.

## Long-running commands (> ~10 minutes)
Whenever a command is expected to take more than ~10 minutes:

1. **Redirect output to a stable log file** under `artifacts/logs/<name>.log`
   (e.g. `artifacts/logs/build_bugsinpy.log`) instead of relying on the tool's
   truncated output.
2. **Give the user the exact command to follow it in another terminal**, run
   from the repo root:

   ```bash
   tail -F artifacts/logs/<name>.log
   ```

   (`less +F artifacts/logs/<name>.log` also works; `-F` keeps following across
   file creation/rotation.)
3. **Print the log path explicitly** so it is easy to find.
4. Prefer **checkpointed, resumable** commands and, where useful, run them in
   the background with the PID next to the log:

   ```bash
   ... > artifacts/logs/<name>.log 2>&1 & echo $! > artifacts/logs/<name>.pid
   ```

This applies to corpus builds (`build`, `build-quixbugs`), long experiment
sweeps, and any Java/Defects4J runs.

## Workflow / definition of done
- After code changes: run tests; if results-related, re-run the affected
  evaluation and compare before/after.
- New experiment: add a `docs/RESULTS_HISTORY.md` row and keep
  `docs/NEXT_2_WEEKS.md` blocks updated.
- In reports, include the exact commands used and the log path.
