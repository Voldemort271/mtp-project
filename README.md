# ML-PMT — Predictive Mutation-Based Fault Localization

A Python fault-localization pipeline that **predicts** mutation-testing outcomes
with a lightweight ML model instead of executing every mutant, delivering a
behavioral (mutation-based) signal at near-spectrum-based (SBFL) cost.

This repository is now organised in two parts.

- **Part 1 (complete, archived)** — the 39-bug BugsInPy corpus and the QuixBugs
  benchmark; the architecture, the expressibility findings, and a full
  retrospective of everything tried and its score impact.
  → [`docs/part1/`](docs/part1/) ·
  [`README_part1.md`](docs/part1/README_part1.md) ·
  [`CHANGELOG_HISTORY.md`](docs/part1/CHANGELOG_HISTORY.md) ·
  [`RESULTS_HISTORY_part1.md`](docs/part1/RESULTS_HISTORY_part1.md)
- **Part 2 (active)** — the next phase: align with the Metallaxis / MUSE /
  Defects4J benchmarks, tackle **omission faults**, and improve the model
  architecture. → [`docs/RESULTS_HISTORY.md`](docs/RESULTS_HISTORY.md) ·
  [`docs/CHANGELOG.md`](docs/CHANGELOG.md)

---

## Where Part 1 left off (carried baseline)

- **BugsInPy** — 39 bugs, 263 mutable fault lines, **10/39 expressible (26%)**.
  SBFL strongest overall (MRR **0.452–0.454**); ML-PMT 0.306; MBFL-real 0.314.
- **BugsInPy expressible** (10) — MBFL-real **0.785**; ML-PMT two-stage 0.654 >
  SBFL 0.617.
- **QuixBugs** — 20 bugs, **13/20 expressible (65%)**; MBFL-real **0.585**,
  ML-PMT 0.353–0.443 (build-sensitive).
- **QuixBugs expressible** (13) — MBFL-real **0.756**; ML-PMT 0.550 > SBFL 0.533.

**Core finding:** localization quality is **expressibility-bound** — the mutation
signal wins where a first-order mutant can reproduce the fault; on structural
real-project faults SBFL wins. The remaining gap for ML-PMT is **prediction
error** (0.45–0.55 vs the 0.79 oracle), not the mutation signal itself.

---

## Part 2 — tracks

| Track | Goal | Docs |
|---|---|---|
| **A. Benchmark alignment** | Reproduce the Metallaxis / MUSE / Defects4J subjects and compare SBFL vs mutation-based FL vs ML-PMT on the same faults, same metric, plus cost. | [`docs/CHANGELOG.md`](docs/CHANGELOG.md) |
| **B. Omission faults** | Handle faults where code is *missing* (no line to blame): mine them, rank insertion points/gaps, add insertion operators, learn a missing-statement predictor. | [`docs/CHANGELOG.md`](docs/CHANGELOG.md) |
| **C. Architecture** | Add propagation/observability features, line-level learning-to-rank, learned SBFL fusion, calibration. | [`docs/CHANGELOG.md`](docs/CHANGELOG.md) |
| **D. Corpus** | Larger, expressibility-aligned corpus without per-project porting pain (expand within 3.11-compatible projects, or move to Java/Defects4J). | [`docs/CHANGELOG.md`](docs/CHANGELOG.md) |

The chronological log of Part-2 experiments (with results as they land) is in
[`docs/RESULTS_HISTORY.md`](docs/RESULTS_HISTORY.md).

---

## Commands (unchanged from Part 1)

Everything runs through `scripts/mlpmt.py`, which delegates to focused scripts:

```bash
uv sync
uv run python scripts/mlpmt.py build      # BugsInPy corpus (add --workers 8)
uv run python scripts/mlpmt.py evaluate   # leave-one-bug-out Top-k / MRR / EXAM
uv run python scripts/mlpmt.py baselines  # SBFL vs real MBFL
uv run python scripts/mlpmt.py train      # fit + save model
uv run python scripts/mlpmt.py test
```

Full pipeline details, architecture, and reproduction steps are in the Part-1
docs: [`docs/part1/README_part1.md`](docs/part1/README_part1.md).

## Project structure (high level)

```
mutation_engine/   # LibCST mutators (23 operator families) + generator
execution/         # sandboxed pytest runner (+ per-test coverage)
features/          # AST depth + parent-node extraction
ml_pmt/            # classifier, ranking, two-stage ranker, predict+rank
scripts/           # build_bugs, evaluate_*, benchmark_time, mlpmt entry point
data/              # pairs.csv + fault_labels.csv (generated)
benchmarks/        # BugsInPy framework + checkouts + venvs (regenerated)
docs/
├── part1/         # archived Part-1 docs, paper, artifact, retrospective
├── RESULTS_HISTORY.md  # Part-2 experiment log
└── CHANGELOG.md    # Part-2 roadmap / upcoming changes
```
