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

**Branch map:** `main` (and `python-bugsinpy`) holds the Python pipeline; the
`java-defects4j` branch adds the generic adapter boundary, the Defects4J/Java
adapter, the Lang-1/Lang-27 spike, and the 10-bug Java evaluation
(`java-spike`, `evaluate-java`). See the Java branch `docs/JAVA_SPIKE.md` and
`docs/RESULTS_HISTORY.md` P2.8–P2.9.

---

## Current state — Python reproduction (P2.10, committed on `main`)

The full pipeline was rebuilt on a fresh environment (logs in
`artifacts/logs/`); `docs/RESULTS_HISTORY.md` P2.10 records the complete run.

- **BugsInPy** — 39 bugs · 78 source versions · 263 fault lines · **237,158
  pairs** (rebuilt corpus; +1,145 rows vs the historical v6 corpus) ·
  **10/39 expressible (26%)**; the expressible set shifted `black-13` →
  `tqdm-2` because the expanded operators remain in `mutation_engine`.
- **Current BugsInPy metrics (fixed SBFL coverage path):** SBFL-ochiai
  **0.451**, SBFL-tarantula 0.445, Hybrid 0.408, ML-PMT 0.315,
  ML-PMT two-stage 0.298, MBFL-real 0.266, MUSE 0.245. On the 10 expressible
  bugs: MBFL-real **0.751**, MUSE 0.671, SBFL-ochiai 0.613, Hybrid 0.564,
  ML-PMT full-univ 0.474, ML-PMT two-stage 0.455, ML-PMT 0.450. Pair model:
  AUC **0.899**, AP 0.479, Brier 0.087.
- **QuixBugs** — 20 bugs · 51,855 pairs · 44 fault lines · **13/20 expressible
  (65%)**; all-bug MRR MUSE 0.594, MBFL-real **0.585**, Hybrid 0.492, SBFL-ochiai
  0.449, SBFL-tarantula 0.408, ML-PMT 0.406 (documented build-sensitivity range
  0.353–0.443).
- **Two run-breaking fixes landed:** SBFL coverage now runs on prepared
  sandboxes with the same test-infra patches as corpus builds (fixes six
  empty thefuck rankings), and the UOI operator no longer wraps nested
  assignment/loop targets (fixes `build_diffuse`). 37 tests pass.
- **Java/Defects4J (`java-defects4j`):** adapter + spike + 10-bug v2 build
  (115,469 rows; strict expressibility 3/10) are landed; next is scaling the
  Java corpus and reproducing that path.

The historical Part-1 carried baseline (v6 corpus, 236,013 rows), kept for
reference: SBFL **0.452–0.454**, ML-PMT 0.305, MBFL-real 0.274, MUSE 0.254;
expressible MBFL-real **0.785**, MUSE 0.705, two-stage 0.654 > SBFL 0.617;
QuixBugs MBFL-real **0.585**, ML-PMT 0.353–0.443.

**Core finding:** localization quality is **expressibility-bound** — the mutation
signal wins where a first-order mutant can reproduce the fault; on structural
real-project faults SBFL wins. The remaining gap for ML-PMT is **prediction
error** (0.45–0.55 vs the 0.79 oracle), not the mutation signal itself.

---

## Part 2 — tracks

| Track | Goal | Docs |
|---|---|---|
| **A. Benchmark alignment** | Reproduce the Metallaxis / MUSE / Defects4J subjects and compare SBFL vs mutation-based FL vs ML-PMT on the same faults, same metric, plus cost. | [`docs/CHANGELOG.md`](docs/CHANGELOG.md) · [`docs/DEFECTS4J_REPLICATION_SPEC.md`](docs/DEFECTS4J_REPLICATION_SPEC.md) |
| **B. Omission faults** | Handle faults where code is *missing* (no line to blame): mine them, rank insertion points/gaps, add insertion operators, learn a missing-statement predictor. | [`docs/CHANGELOG.md`](docs/CHANGELOG.md) |
| **C. Architecture** | Add propagation/observability features, line-level learning-to-rank, learned SBFL fusion, calibration. | [`docs/CHANGELOG.md`](docs/CHANGELOG.md) |
| **D. Corpus** | Larger, expressibility-aligned corpus without per-project porting pain (expand within 3.11-compatible projects, or move to Java/Defects4J). | [`docs/CHANGELOG.md`](docs/CHANGELOG.md) |

Current Part-2 status: Track A — replication spec + corrected Defects4J
estimate done; Java adapter/spike/10-bug evaluation on `java-defects4j`; 50-bug
scale next. Track B — omission mining done (84 labeled rows; 35/64 BugsInPy
omission-like); gap ranking/predictor next. Track C — ranker/calibration/fusion
and static propagation tried, no robust cheap lift; dynamic signal open. Track D
— Python corpus rebuilt (237k rows); Java/Defects4J is the aligned target.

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
  --faults artifacts/java_spike/fault_labels.csv               # Java SBFL/MBFL/ML-PMT eval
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
two-week working plan is [`docs/NEXT_2_WEEKS.md`](docs/NEXT_2_WEEKS.md). On the
`java-defects4j` branch, `mlpmt.py` additionally exposes `java-spike` and
`evaluate-java` (see `docs/JAVA_SPIKE.md` there and step 2 of
`docs/NEXT_2_WEEKS.md`).

## Project structure (high level)

```
mutation_engine/   # LibCST mutators (23 operator families) + generator
execution/         # sandboxed pytest runner (+ per-test coverage)
features/          # AST depth + parent-node extraction
ml_pmt/            # classifier, ranking, two-stage ranker, predict+rank
scripts/           # mlpmt.py entry point + _common.py helpers; builders,
                   # evaluators, experiment_* and diagnostic scripts
adapters/          # (java-defects4j branch) generic corpus builder + Python/Java adapters
data/              # pairs.csv + fault_labels.csv (tracked BugsInPy corpus; rebuilt in P2.10)
benchmarks/        # BugsInPy framework + checkouts + venvs (regenerated, ignored)
docs/
├── part1/         # archived Part-1 README, history, changelog, paper, figures
├── RESULTS_HISTORY.md  # Part-2 experiment log
├── CHANGELOG.md   # Part-2 roadmap / upcoming changes
└── NEXT_2_WEEKS.md # current two-week working plan (Blocks 1–4)
```
