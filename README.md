# ML-PMT — Predictive Mutation-Based Fault Localization

A fault-localization pipeline for Python that **predicts** mutation-testing outcomes with a lightweight ML model instead of executing every mutant, delivering a behavioral (mutation-based) signal that beats real MBFL at near-spectrum-based (SBFL) cost.

It is evaluated on real BugsInPy bugs. Current slice: **40 bugs** across `tqdm`, `thefuck`, and `black` (with their fixed versions as clean training groups), **284,710 test–mutant pairs**, 312 known fault lines, and **19 operator families**. The mutation engine covers operator swaps, literals, negation, argument removal, index perturbation, string/regex perturbations, and more. The build is deterministic (sandboxed mutant runs, fixed hash seed, flaky-cell guard, fault-agnostic sampling) and parallelized.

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

The fine-grained scripts are also runnable directly: `scripts/build_bugs.py`, `scripts/evaluate_localization.py`, `scripts/evaluate_baselines.py`, `scripts/evaluate_diffuse.py`, `scripts/compare_models.py`, `scripts/benchmark_time.py`, `scripts/run_all.py`, `scripts/train_model.py`, `scripts/localize.py`, `scripts/experiment_fusion.py` (fusion sweep), `scripts/experiment_repair_model.py` (repair-signal experiment).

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

The results on this slice qualify the "MBFL is more accurate" claim: even with our 19-operator set, most faults have no outcome-flipping mutant (~10/40 are expressible), so the mutation signal only pays off where the operators can express the fault. **ML-PMT** learns to *predict* mutation outcomes, so the behavioral signal is available at SBFL-like cost instead of paying per-mutant execution.

On the corrected forty-bug slice, all methods land in a narrow band: SBFL 0.340, ML-PMT 0.305, and a **weighted-mean fusion** 0.356. The earlier "hybrid 0.758" came from a coverage-collection bug (see [Performance comparison](#performance-comparison)); the size/diffusion complementarity story is under re-verification.

The premise remains the standard MBFL assumption — lines whose synthetic mutants perturb test outcomes are more likely to hold the real fault — with the executions moved from inference into a one-time, amortized training step.

---

## Architecture

Four stages, wired end to end:

| Stage | Module | What it does |
|---|---|---|
| Mutation engine | `mutation_engine/` | LibCST transformers generate mutants across 19 operator families: **MOR** (`+ - * / @`), **ROOR** (`== != < <= > >=`, `in`, `is`), **COR** (`and`/`or`), **CBR** (drop one boolean operand), **ASR** (`+= -= *= /=`), **LCR** (numeric/boolean literals), **NOTR** (`not`), **AAR** (argument removal), **INX** (index/slice), **UOI** (unary insert/remove), **LVR** (literal-value), **SCP** (string/regex), **ATTR**, **CDR**, **RTR**, **ARC**, **EXM**, **SVR**, **BOR**. Operators are attributed to the operator token's line so multi-line boolean expressions localize correctly. |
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

The corpus build (~7-8 h parallel for 40 bugs; scales ~linearly with worker count) is the amortized MBFL-real pass: train once, then ~0 marginal execution per bug. The build runs mutants in disposable sandboxes with a fixed hash seed and a flaky-cell guard, so a killed run cannot corrupt the source checkouts.

---

## Performance comparison

> **Correction (v5):** earlier numbers (SBFL 0.507 / hybrid 0.758) were inflated
> by a coverage-collection bug — black coverage was silently empty, so black
> bugs scored rank 1 from empty rankings. See
> [`docs/RESULTS_HISTORY.md`](docs/RESULTS_HISTORY.md#v5--coverage-collection-fix-current).
> The corrected numbers are below.

Measured on the **forty-bug** slice with leave-one-bug-out (a bug's own buggy
and fixed versions are excluded from training). Every method ranks the same
covered-line universe per fault file.

```
                         top1  top5    mrr
Fusion (weighted mean)   0.300 0.400  0.356
SBFL (ochiai)            0.275 0.375  0.340
Hybrid (max fusion)      0.250 0.375  0.327
ML-PMT (mutation only)   0.250 0.350  0.305
```

The **weighted-mean fusion** (mean mutant collapse, α≈0.3–0.4 on the normalized
mutation score) is the best measured method. The fixed `max()` fusion is
actually *worse* than SBFL alone. Pair-prediction model: ROC AUC 0.891,
average precision 0.585.

**On expressible bugs** (10/40, faults with a flipping mutant):

```
                     top1    mrr
Fusion (weighted)    0.50  0.615
SBFL-ochiai          0.50  0.613
Hybrid (max)         0.40  0.563
ML-PMT (predicted)   0.40  0.473
```

On this slice SBFL is competitive even where a flipping mutant exists — ML-PMT
wins only on the two tqdm bugs (ranks 72/139 vs SBFL 182/272) and loses on the
thefuck bugs (SBFL ranks 1–2 vs ML-PMT 4–12). The earlier "ML-PMT dominates
expressible bugs" reading was an artifact of the broken SBFL.

**The size / coverage-diffusion complementarity is under re-verification.** The
v4 split (ML-PMT 0.669 vs SBFL 0.203 on small files; 0.513 vs 0.113 on diffuse
coverage) was computed with the buggy SBFL and is **not reproduced here**. Treat
the "diffuse → mutation, discriminative → SBFL" narrative as provisional until
re-run against the fixed coverage.

**Exact wall-clock per bug** (`scripts/benchmark_time.py`): MBFL-real ~123 s |
ML-PMT ~84 s | SBFL ~4 s. The structural win is in **test execution**: MBFL runs
the suite ~280×/bug (one per mutant), ML-PMT 2× (baseline + coverage, no mutant
execution) — roughly **~110× fewer test executions**.

**Reading these honestly:**
- **Everything is in a narrow band (~0.30–0.36 MRR).** No method dominates on
  this slice; the earlier wide spread (SBFL 0.507 / hybrid 0.758) was a
  coverage-bug artifact.
- **The weighted-mean fusion is the best measured method** (0.356), but its
  margin over SBFL (0.340) is small.
- **Expressibility is the binding constraint**: only ~10/40 bugs have a mutant
  that flips a failing test, and the mutation signal cannot help the rest.
- **ML-PMT is a fast approximation, not a standalone winner**: it stays within
  SBFL's order of magnitude at ~2 test runs/bug instead of ~280, and is the
  better signal only on the small tqdm bugs.
- Still not comparable to published BugsInPy numbers: the slice is 40 bugs and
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

Caveat on the diffuse numbers: the modules were engineered so that, in most cases, only the fault line has a mutant that flips a failing test — so a perfect score there is partly an artifact of the construction. This benchmark shows the *mechanism* (mutation finds faults coverage cannot), not that the predicted model generalizes to arbitrary diffuse code. The corresponding real-BugsInPy size/diffusion split is **under re-verification** (its v4 numbers used the buggy SBFL), so it is not cited as confirmation here.

---

## Project structure

```
target_model/        # synthetic NumPy Markowitz subject + oracle (smoke demo)
diffuse/             # diffuse-coverage benchmark modules (SBFL-weak setting)
mutation_engine/     # LibCST mutators (19 operator families) + generator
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