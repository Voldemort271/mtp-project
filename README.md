# ML-PMT — Predictive Mutation-Based Fault Localization

A fault-localization pipeline for Python that **predicts** mutation-testing outcomes with a lightweight ML model instead of executing every mutant, delivering a behavioral (mutation-based) signal that beats real MBFL at near-spectrum-based (SBFL) cost.

It is evaluated on real BugsInPy bugs. Current slice: **38 bugs** across `tqdm`, `thefuck`, and `black` (with their fixed versions as clean training groups), **281,134 test–mutant pairs**, 306 known fault lines, and **18 operator families**. The mutation engine covers operator swaps, literals, negation, argument removal, index perturbation, string/regex perturbations, and more. The build is deterministic (sandboxed mutant runs, fixed hash seed, flaky-cell guard, fault-agnostic sampling) and parallelized.

> Historical results and the changelog are preserved in
> [`docs/RESULTS_HISTORY.md`](docs/RESULTS_HISTORY.md).

---

## Commands

Everything is run through the streamlined entry point (`scripts/mlpmt.py`), which delegates to focused scripts kept as the source of truth.

```bash
# install deps (once)
uv sync                      # or: uv pip install -r requirements.txt

# pipeline
uv run python scripts/mlpmt.py build        # build the BugsInPy historical corpus (add --workers 8 to parallelize)
uv run python scripts/mlpmt.py status       # show corpus/model status
uv run python scripts/mlpmt.py train        # fit + save model -> artifacts/model.joblib
uv run python scripts/mlpmt.py evaluate     # leave-one-bug-out Top-k / MRR / EXAM
uv run python scripts/mlpmt.py pairs        # pair-prediction metrics (AUC / AP / Brier)
uv run python scripts/mlpmt.py baselines    # compare vs SBFL and real-execution MBFL
uv run python scripts/mlpmt.py compare      # model-configuration comparison
uv run python scripts/mlpmt.py demo         # synthetic smoke demo

# line scoring can be the fixed Metallaxis formula (default) or a learned
# two-stage ranker (pair model + line ranker):
uv run python scripts/mlpmt.py train --scoring two-stage
uv run python scripts/mlpmt.py evaluate --scoring two-stage

# rank lines for a NEW buggy program with a saved model
uv run python scripts/mlpmt.py localize \
  --candidates data/candidate_pairs.csv \
  --baseline-tests data/baseline_tests.csv

# tests
uv run python scripts/mlpmt.py test         # add `-- -q` to pass pytest args
```

The fine-grained scripts are also runnable directly: `scripts/build_bugs.py`, `scripts/evaluate_localization.py`, `scripts/evaluate_baselines.py`, `scripts/evaluate_diffuse.py`, `scripts/compare_models.py`, `scripts/benchmark_time.py`, `scripts/run_all.py`, `scripts/train_model.py`, `scripts/localize.py`.

---

## Reproducing from a fresh clone

The source, deps, and lockfile are committed; the BugsInPy benchmark environment is not (it is large and regenerable). One command provisions everything — project deps, the BugsInPy framework clone, per-project test venvs (Python 3.11), all buggy/fixed checkouts — and is idempotent:

```bash
uv run python scripts/setup_benchmark.py          # provision the environment
uv run python scripts/setup_benchmark.py --build  # ... and build the corpus afterwards
```

Notes:
- Requires `git`, `uv`, and network access (the first run clones BugsInPy and each project's history; checkouts take ~1–2 hours).
- `scripts/setup_benchmark.py` handles the per-project Python version and test deps (nose/mock for thefuck, attrs/typed-ast for black, etc.) and applies the thefuck conftest patch automatically via `build_bugs.py`.

Then reproduce the results:

```bash
uv run python scripts/build_bugs.py --workers 8   # ~45 min, deterministic
uv run python scripts/run_all.py                  # train + evaluate + baselines + timing
uv run python scripts/evaluate_diffuse.py         # diffuse-coverage benchmark (no benchmark env needed)
```

If you only want the parts that need no benchmark setup (engine, synthetic demo, diffuse benchmark, most tests), skip the provisioning and run `demo.py`, `build_corpus.py`, and `evaluate_diffuse.py` directly. The `data/pairs.csv`-based scripts and the leave-one-bug-out tests require the provisioned benchmark and corpus build to have run.

---

## Motivation: why predict mutation outcomes?

Fault localization ranks source lines by how likely they contain the bug. Two families dominate:

- **SBFL** (Ochiai, Tarantula): one coverage run; ranks lines by how much failing tests execute them. Cheap and strong when the failing test's executed lines distinguish the fault, but coverage is a weak signal when many lines share the same execution path.
- **MBFL** (Metallaxis): ranks lines whose *mutants change test outcomes* — a behavioral signal. It is more accurate than SBFL **when a rich mutation operator set can express the fault** (a mutant on the fault line flips a failing test), but that advantage is expensive: every mutant must be executed against the test suite.

The results on this slice qualify that "MBFL is more accurate" claim: even with our 18-operator set, most faults have no outcome-flipping mutant, so real MBFL (MRR 0.26) does **not** beat SBFL (0.51). The lesson is not that MBFL is weak, but that the mutation signal only pays off where the operators can express the fault. The more precise finding — the one this project is built around — is that **the mutation signal and the coverage signal are complementary**:

- **ML-PMT** learns to *predict* mutation outcomes, so the behavioral signal can be had at SBFL-like cost instead of paying per-mutant execution.
- **The hybrid** fuses the predicted-mutation signal onto SBFL's coverage universe. It is the best overall method (MRR 0.758) *because* it captures both regimes: SBFL's coverage wins when coverage is discriminative, ML-PMT's mutation prediction wins when coverage is diffuse (see [Performance comparison](#performance-comparison)).

The premise remains the standard MBFL assumption — lines whose synthetic mutants perturb test outcomes are more likely to hold the real fault — with the executions moved from inference into a one-time, amortized training step.

---

## Architecture

Four stages, wired end to end:

| Stage | Module | What it does |
|---|---|---|
| Mutation engine | `mutation_engine/` | LibCST transformers generate mutants across 18 operator families: **MOR** (`+ - * / @`), **ROOR** (`== != < <= > >=`, `in`, `is`), **COR** (`and`/`or`), **ASR** (`+= -= *= /=`), **LCR** (numeric/boolean literals), **NOTR** (`not`), **AAR** (argument removal), **INX** (index/slice), **UOI** (unary insert/remove), **LVR** (literal-value), **SCP** (string/regex), **ATTR**, **CDR**, **RTR**, **ARC**, **EXM**, **SVR**, **BOR**. Operators are attributed to the operator token's line so multi-line boolean expressions localize correctly. |
| Execution runner | `execution/` | Runs real pytest per mutant in a subprocess; per-test results from junitxml and per-test line coverage from pytest-cov contexts. (`runner.py` is the in-process runner for the synthetic demo.) |
| Feature extraction | `features/` | One row per `(source_version, mutant, test)` with `mutation_type`, `mutated_operator`, `replacement_operator`, AST depth, parent node type, per-test coverage, and baseline test result. |
| Model & ranker | `ml_pmt/` | Gradient-boosted classifier (ordinal-encoded operator features) predicts per-test outcome-change probabilities, aggregated into an Ochiai/Metallaxis-style line score. |

**Ranking formula** (Metallaxis adaptation):

$$Suspiciousness(s) = \frac{f_{killed}(s)}{\sqrt{F \times (f_{killed}(s) + p_{killed}(s))}}$$

where `F` is the number of failing tests, and `f_killed`/`p_killed` are the predicted failing- and passing-test counts whose outcomes change for at least one mutant on line `s` (multiple mutants per line collapse by **mean** probability per test).

---

## Pipeline vs MBFL-real

Both methods use the same mutants and the same ranking formula; they differ in where execution happens.

```
TRAINING (one-time, amortized):
  for each historical bug:
    generate mutants → execute each against the tests → label per-test outcome changes
  ── this IS MBFL-real execution, done once and reused as training labels ──

INFERENCE (per new bug):
  ML-PMT:    2 test runs (1 baseline for pass/fail + 1 coverage)
             → generate mutants (no execution)
             → predict per-test outcome-change probabilities
             → rank lines
  MBFL-real: 1 baseline test run
              → execute EVERY mutant against the tests (~280 test-suite runs/bug here)
              → rank lines from real outcomes
  SBFL:      1 coverage run → rank by coverage overlap
```

**Cost comparison** on this slice (test-suite runs per bug):

| Method | Execution cost per new bug | Where |
|---|---|---|
| SBFL | 1 coverage run | cheapest |
| ML-PMT (inference) | 2 test runs (baseline + coverage) + ~70 ms model | same order as SBFL |
| MBFL-real | ~280 mutant test-suite runs | paid every bug |

The corpus build (~7-8 h parallel for 38 bugs; scales ~linearly with worker count) is the amortized MBFL-real pass: train once, then ~0 marginal execution per bug. The build runs mutants in disposable sandboxes with a fixed hash seed and a flaky-cell guard, so a killed run cannot corrupt the source checkouts.

---

## Performance comparison

Measured on the thirty-eight-bug slice with leave-one-bug-out (a bug's own buggy
and fixed versions are excluded from training). The **hybrid** fuses the
predicted mutation signal onto SBFL's full line universe: each line scores
`max(normalized Ochiai, normalized mutation score)`.

```
                       top1  top5  top10    mrr    exam
Hybrid (SBFL+pred)     0.684 0.816 0.842  0.758  0.595
SBFL (ochiai/tarantula) 0.447 0.579 0.711  0.507  1.074
ML-PMT (predicted)     0.263 0.289 0.447  0.297  0.456
ML-PMT (two-stage)     0.211 0.368 0.421  0.291  0.450
ML-PMT full-univ (2stg) 0.184 0.421 0.474  0.295  0.444
MBFL-real (Metallaxis) 0.184 0.395 0.421  0.264  0.482
```

Pair-prediction model: ROC AUC 0.891, average precision 0.585.

**On expressible bugs** (8/38, faults with a flipping mutant) the mutation
signal is the strongest:

```
                     top1    mrr
MBFL-real            0.625  0.716
Hybrid (SBFL+pred)   0.375  0.564
ML-PMT (predicted)   0.500  0.538
SBFL-ochiai          0.000  0.141
```

**The complementarity finding** (the core result) — split by program size and,
more precisely, by coverage diffusion:

```
                        ML-PMT   MBFL    SBFL   Hybrid
small   (<500 LOC)       0.669  0.531   0.203    0.789
large   (>=500 LOC)      0.026  0.070   0.728    0.736

discriminative coverage  0.081     —     0.901    0.952
diffuse coverage         0.513     —     0.113    0.565
```

Mutation-based FL wins when failing-test coverage is *diffuse*; SBFL wins when
it is *discriminative*; the hybrid dominates both. This is the same mechanism
as the synthetic `diffuse/` benchmark below, now demonstrated on real BugsInPy
bugs.

**Exact wall-clock per bug** (`scripts/benchmark_time.py`): MBFL-real ~123 s |
ML-PMT ~84 s | SBFL ~4 s. The structural win is in **test execution**: MBFL runs
the suite ~280×/bug (one per mutant), ML-PMT 2× (baseline + coverage, no mutant
execution) — roughly **~110× fewer test executions**.

**Reading these honestly:**
- **SBFL is strongest on the full slice** (0.507) because most faults live in
  large files with *discriminative* coverage — the regime SBFL excels at.
- **The hybrid is the best overall method** (0.758) because it captures both
  regimes (SBFL's coverage + ML-PMT's mutation prediction).
- **ML-PMT beats SBFL decisively on small/diffuse-coverage programs**
  (0.669 vs 0.203), and on the expressible subset (0.538 vs 0.141).
- **Expressibility is the binding constraint**: on the 8 expressible bugs,
  MBFL-real reaches 0.716 and ML-PMT 0.538.
- Still not comparable to published BugsInPy numbers: the slice is 38 bugs and
  the engine expresses only a subset of fault types.

### Where SBFL is weak: the diffuse-coverage benchmark

`diffuse/` + `scripts/evaluate_diffuse.py` provide a complementary benchmark in which every test covers the fault line (diffuse coverage), so coverage cannot discriminate the fault. There, the mutation signal dominates:

```
                              top1    mrr  rank   exam
ML-PMT (diffuse LOO)           1.0  1.000   1.0  0.102
MBFL-real                      0.8  0.840   1.8  0.169
SBFL-ochiai                    0.0  0.263   4.0  0.497
ML-PMT (trained on BugsInPy)   0.0  0.112   9.2  0.923
```

This demonstrates the complementarity: **SBFL wins when coverage is discriminative; the mutation signal (real, and predicted when trained on the same distribution) wins when coverage is diffuse.** It also shows the predicted model does not transfer across fault distributions without matching training data.

Caveat on the diffuse numbers: the modules were engineered so that, in most cases, only the fault line has a mutant that flips a failing test — so a perfect score there is partly an artifact of the construction. This benchmark shows the *mechanism* (mutation finds faults coverage cannot), not that the predicted model generalizes to arbitrary diffuse code. The **real-BugsInPy size/diffusion split** above (ML-PMT 0.513 vs SBFL 0.113 on diffuse coverage) is the non-synthetic confirmation of this same mechanism.

---

## Project structure

```
target_model/        # synthetic NumPy Markowitz subject + oracle (smoke demo)
diffuse/             # diffuse-coverage benchmark modules (SBFL-weak setting)
mutation_engine/     # LibCST mutators (18 operator families) + generator
execution/           # subprocess pytest runner (+ coverage contexts); in-process runner
features/            # AST depth + parent-node extraction
ml_pmt/              # classifier, label derivation, grouped split, ranking, predict+rank
scripts/
├── mlpmt.py         # streamlined entry point (all modes)
├── build_bugs.py    # BugsInPy historical corpus builder
├── build_corpus.py  # synthetic corpus (smoke tests)
├── scan_bugs.py     # diagnostic: fault lines + mutability per bug
├── compare_models.py# model-configuration comparison
├── evaluate_baselines.py   # SBFL + real-MBFL comparison (full metrics table)
├── benchmark_time.py       # exact wall-clock timing per method
├── build_diffuse.py        # diffuse-coverage benchmark corpus
├── evaluate_diffuse.py     # SBFL vs MBFL/ML-PMT on the diffuse set
├── run_all.py              # full train→evaluate→benchmark pipeline
├── evaluate_localization.py# leave-one-bug-out metrics
├── evaluate_model.py       # pair metrics
├── train_model.py / localize.py / demo.py / run_tests.py
tests/               # test_model, test_scripts, test_upstream (24 tests)
data/                # generated pairs.csv + fault_labels.csv
benchmarks/          # BugsInPy framework + per-bug buggy/fixed checkouts + venvs
docs/ML-PMT.md       # full project spec
docs/RESULTS_HISTORY.md  # results history + changelog (past results preserved)
pyproject.toml       # deps + pytest config
requirements.txt
```

Full design rationale and implementation details: [docs/ML-PMT.md](docs/ML-PMT.md).