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
  SBFL strongest overall (MRR **0.452–0.454**); ML-PMT 0.305; MBFL-real 0.274; MUSE 0.254.
- **BugsInPy expressible** (10) — MBFL-real **0.785**; MUSE 0.705; ML-PMT two-stage 0.654 >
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

## Commands

One entry point — `scripts/mlpmt.py` — delegates to the focused scripts (run
`uv run python scripts/mlpmt.py <mode> --help` for options).

```bash
uv sync

# environment + corpora
uv run python scripts/mlpmt.py setup              # provision BugsInPy (clone + venvs)
uv run python scripts/mlpmt.py build --workers 8  # build the BugsInPy corpus
uv run python scripts/mlpmt.py build-quixbugs     # build the QuixBugs corpus
uv run python scripts/mlpmt.py status             # corpus/model status

# train + evaluate
uv run python scripts/mlpmt.py train              # fit + save the model
uv run python scripts/mlpmt.py evaluate           # BugsInPy LOO Top-k / MRR / EXAM
uv run python scripts/mlpmt.py evaluate-quixbugs  # QuixBugs metrics
uv run python scripts/mlpmt.py pairs              # pair metrics (AUC/AP/Brier)
uv run python scripts/mlpmt.py baselines          # SBFL vs real MBFL
uv run python scripts/mlpmt.py benchmark          # exact wall-clock timing
uv run python scripts/mlpmt.py diffuse            # diffuse-coverage benchmark
uv run python scripts/mlpmt.py compare            # model-configuration comparison

# experiments + full pipeline
uv run python scripts/mlpmt.py experiments --corpus bugsinpy  # Block-1, bootstrap CIs
uv run python scripts/mlpmt.py experiments --corpus quixbugs
uv run python scripts/mlpmt.py omission                        # omission-fault mining
uv run python scripts/mlpmt.py d4j-estimate                    # Defects4J expressibility estimate
uv run python scripts/mlpmt.py java-spike --bugs Lang-1        # Java/Defects4J spike corpus
uv run python scripts/mlpmt.py evaluate-java --pairs artifacts/java_spike/pairs.csv \
  --faults artifacts/java_spike/fault_labels.csv                # Java SBFL/MBFL/ML-PMT eval
uv run python scripts/mlpmt.py run-all                         # train -> eval -> baselines -> timing

# inference + tests
uv run python scripts/mlpmt.py localize --model artifacts/model.joblib \
  --candidates data/candidate_pairs.csv --baseline-tests data/baseline_tests.csv
uv run python scripts/mlpmt.py demo
uv run python scripts/mlpmt.py test -- -q
```

`setup` is needed once (BugsInPy only); `build-quixbugs`, `diffuse`, `demo` and
`test` need no benchmark environment. Full architecture/reproduction details are
in [`docs/part1/README_part1.md`](docs/part1/README_part1.md); the current
two-week working plan is [`docs/NEXT_2_WEEKS.md`](docs/NEXT_2_WEEKS.md).

## Project structure (high level)

```
mutation_engine/   # LibCST mutators (23 operator families) + generator
execution/         # sandboxed pytest runner (+ per-test coverage)
features/          # AST depth + parent-node extraction
ml_pmt/            # classifier, ranking, two-stage ranker, predict+rank
scripts/           # mlpmt.py entry point + _common.py helpers; builders,
                   # evaluators, experiment_* and diagnostic scripts
data/              # pairs.csv + fault_labels.csv (generated)
benchmarks/        # BugsInPy framework + checkouts + venvs (regenerated)
docs/
├── part1/         # archived Part-1 README, history, changelog, paper, figures
├── RESULTS_HISTORY.md  # Part-2 experiment log
├── CHANGELOG.md   # Part-2 roadmap / upcoming changes
└── NEXT_2_WEEKS.md # current two-week working plan (Blocks 1–4)
```
