# ML-PMT — Predictive Mutation-Based Fault Localization

A fault-localization pipeline for Python that **predicts** mutation-testing outcomes with a lightweight ML model instead of executing every mutant, delivering a behavioral (mutation-based) signal at near-spectrum-based (SBFL) cost. On the BugsInPy corpus, SBFL is the strongest method overall; ML-PMT is a fast approximation of the mutation signal and the best signal only where a fault is *expressible* by the operators.

It is evaluated on real BugsInPy bugs. Current slice: **39 bugs** across `tqdm`, `thefuck`, and `black` (with their fixed versions as clean training groups), **236,013 test–mutant pairs**, and **263 mutable fault lines** (311 raw minus 48 blank/comment-only lines no operator can mutate). The BugsInPy corpus was built with a **19-operator subset**; the engine exposes **23 operator families** (QuixBugs uses the full set). The mutation engine covers operator swaps, literals, negation, argument removal, index perturbation, string/regex perturbations, and more. The BugsInPy build is deterministic (sandboxed mutant runs, fixed hash seed, flaky-cell guard, fault-agnostic sampling) and parallelized.

> Historical results and the changelog are preserved in
> [`RESULTS_HISTORY_part1.md`](RESULTS_HISTORY_part1.md).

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

The fine-grained scripts are also runnable directly: `scripts/build_bugs.py`, `scripts/build_quixbugs.py`, `scripts/evaluate_localization.py`, `scripts/evaluate_baselines.py`, `scripts/evaluate_quixbugs.py`, `scripts/evaluate_diffuse.py`, `scripts/compare_models.py`, `scripts/benchmark_time.py`, `scripts/run_all.py`, `scripts/train_model.py`, `scripts/localize.py`, `scripts/experiment_fusion.py` (fusion sweep), `scripts/experiment_repair_model.py` (repair-signal experiment).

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
uv run python scripts/build_bugs.py --workers 8   # full build: hours (see RESULTS_HISTORY_part1.md); deterministic
uv run python scripts/run_all.py                  # train + evaluate + baselines + timing
uv run python scripts/evaluate_diffuse.py         # diffuse-coverage benchmark (no benchmark env needed)
```

If you only want the parts that need no benchmark setup (engine, synthetic demo, diffuse benchmark, most tests), skip the provisioning and run `demo.py`, `build_corpus.py`, and `evaluate_diffuse.py` directly. The `data/pairs.csv`-based scripts and the leave-one-bug-out tests require the provisioned benchmark and corpus build to have run.

---

## Motivation: why predict mutation outcomes?

Fault localization ranks source lines by how likely they contain the bug. Two families dominate:

- **SBFL** (Ochiai, Tarantula): one coverage run; ranks lines by how much failing tests execute them. Cheap and strong when the failing test's executed lines distinguish the fault, but coverage is a weak signal when many lines share the same execution path.
- **MBFL** (Metallaxis): ranks lines whose *mutants change test outcomes* — a behavioral signal. It is more accurate than SBFL **when a rich mutation operator set can express the fault** (a mutant on the fault line flips a failing test), but that advantage is expensive: every mutant must be executed against the test suite.

The results on this slice qualify the "MBFL is more accurate" claim: even with our 19-operator set, most faults have no outcome-flipping mutant (~10/39 are expressible), so the mutation signal only pays off where the operators can express the fault. **ML-PMT** learns to *predict* mutation outcomes, so the behavioral signal is available at SBFL-like cost instead of paying per-mutant execution.

On the clean 39-bug slice, **SBFL is the strongest method overall** (MRR 0.452–0.454), ahead of the hybrid (0.407) and ML-PMT (0.306–0.339). The earlier "hybrid 0.758 / SBFL 0.507" ordering was a measurement-bug artifact (see [Performance comparison](#performance-comparison)); the size/diffusion complementarity story is not supported by the clean results.

The premise remains the standard MBFL assumption — lines whose synthetic mutants perturb test outcomes are more likely to hold the real fault — with the executions moved from inference into a one-time, amortized training step.

---

## Architecture

Four stages, wired end to end:

| Stage | Module | What it does |
|---|---|---|
| Mutation engine | `mutation_engine/` | LibCST transformers generate mutants across 23 operator families: **MOR** (`+ - * / @`), **ROOR** (`== != < <= > >=`, `in`, `is`), **COR** (`and`/`or`), **CBR** (drop one boolean operand), **OSW** (operand swap), **ASR** (`+= -= *= /=` + bitwise `&= |= ^= <<= >>=`), **LCR** (numeric/boolean literals), **NOTR** (`not`), **AAR** (argument removal), **INX** (index/slice), **VPM** (variable ±1), **UOI** (unary insert/remove), **LVR** (literal-value), **SCP** (string/regex), **ASW** (attribute-name swap), **ATTR**, **CDR**, **RTR**, **ARC**, **EXM**, **FCS** (`any`/`all`, `min`/`max`), **SVR**, **BOR**. Operators are attributed to the operator token's line so multi-line boolean expressions localize correctly. |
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
              → execute EVERY mutant against the tests (~275 test-suite runs/bug here)
              → rank lines from real outcomes
  SBFL:      1 coverage run → rank by coverage overlap
```

**Cost comparison** on this slice (test-suite runs per bug):

| Method | Execution cost per new bug | Where |
|---|---|---|
| SBFL | 1 coverage run | cheapest |
| ML-PMT (inference) | 2 test runs (baseline + coverage) + ~70 ms model | same order as SBFL |
| MBFL-real | ~275 mutant test-suite runs | paid every bug |

The corpus build (~7–8 h at 4 workers for 39 bugs; scales ~linearly with worker count) is the amortized MBFL-real pass: train once, then ~0 marginal execution per bug. The build runs mutants in disposable sandboxes with a fixed hash seed and a flaky-cell guard, so a killed run cannot corrupt the source checkouts.

---

## Performance comparison

> **Correction (v6):** the corpus was rebuilt so that (a) only bug-related
> failing tests are kept (a test must fail on buggy and pass on fixed), (b)
> fixed versions are clean (0% failing, was 15.9%), and (c) the baseline is
> computed once per version. Combined with the v5 coverage/file-path fixes,
> all earlier numbers are superseded. See
> [`RESULTS_HISTORY_part1.md`](RESULTS_HISTORY_part1.md#v6--clean-corpus-build).

Measured on the **39-bug** clean slice with leave-one-bug-out (a bug's own
buggy and fixed versions are excluded from training). Every method ranks the
same covered-line universe per fault file.

```
                         top1  top5    mrr
SBFL-tarantula           0.333 0.564  0.454
SBFL-ochiai              0.359 0.513  0.452
Hybrid (SBFL+pred)       0.282 0.513  0.407
ML-PMT (two-stage)       0.256 0.385  0.339
MBFL-real                0.256 0.359  0.314
ML-PMT (predicted)       0.231 0.333  0.306
ML-PMT full-univ (2stg)  0.231 0.359  0.303
```

Pair-prediction model: ROC AUC 0.828, average precision 0.474.

**On expressible bugs** (10/39, faults with a flipping mutant):

```
                     top1    mrr
MBFL-real            0.70  0.785
ML-PMT (two-stage)   0.50  0.654
SBFL-ochiai          0.50  0.617
SBFL-tarantula       0.40  0.600
Hybrid               0.40  0.569
ML-PMT (predicted)   0.40  0.535
```

**Reading these honestly:**
- **SBFL is the best method overall** (0.452–0.454). The **hybrid is worse than
  SBFL** (0.407) — fusing a weak mutation signal by `max` displaces
  coverage-ranked lines.
- **On expressible bugs, real MBFL wins** (0.785), and ML-PMT two-stage (0.654)
  beats SBFL (0.617). The mutation signal only pays off where the operators can
  express the fault (10/39 bugs).
- **ML-PMT is a fast approximation, not a standalone winner.** It does not beat
  SBFL in aggregate; its value is cost (≈2 test runs/bug vs ≈275 mutant runs)
  and the expressible-bug regime.
- The earlier "hybrid 0.758 / SBFL 0.507" ordering was entirely a
  measurement-bug artifact; the "complementarity / diffuse-coverage" narrative
  is **not supported** by the clean results.

**Exact wall-clock per bug** (`scripts/benchmark_time.py`, capped at 60 mutants):
MBFL-real 60.6 s | ML-PMT 68.9 s | SBFL 3.0 s. The ML-PMT figure includes the
per-bug model refit (leave-one-bug-out training) on top of its two test runs;
inference alone is those two runs plus a ~70 ms model. The benchmark
under-represents MBFL because it executes only 60 mutants; at the full-corpus
cost (~275 mutant runs/bug) ML-PMT's inference is far cheaper.

### The expressible regime: QuixBugs

QuixBugs is a **separate** benchmark of small programs with **single-line bugs
from the Quixey Challenge** — real programmer mistakes (not synthetic
mutations), but in tiny algorithmic programs rather than real projects. It is
kept separate from BugsInPy (`data/quixbugs/`, `scripts/build_quixbugs.py`,
`scripts/evaluate_quixbugs.py`).

With the operator expansion it is **65% expressible (13/20)** vs BugsInPy's 26%
— and the method ranking **flips**:

```
                        BugsInPy (39)   QuixBugs (20)
expressible             26%             65%
best method             SBFL  0.452–0.454  MBFL-real  0.585
ML-PMT                  0.306          0.35–0.44 (build-sensitive)
```

Full-pipeline rebuild (`scripts/build_quixbugs.py` → `scripts/evaluate_quixbugs.py`,
~6 min: 5m52s build + 12s eval); aggregate over the 18 bugs with SBFL coverage:

```
                 top1  top5  top10    mrr
MBFL-real        0.389 0.833 0.889  0.585
Hybrid           0.278 0.833 0.889  0.486
SBFL-ochiai      0.222 0.778 0.889  0.449
ML-PMT           0.278 0.722 0.889  0.443
SBFL-tarantula   0.167 0.778 0.889  0.408
```

ML-PMT over all 20 bugs: MRR 0.474, top-10 0.90; expressible subset (13):
MRR 0.550, top-10 **1.00**. **Build sensitivity:** ~0.6% of mutant rows flip
between builds (per-test timeout/coverage on complexity-changing mutants), so
the model-based methods move while MBFL-real and SBFL do not; an earlier build
of the same corpus gave ML-PMT 0.353 (expressible 0.427). Cite ML-PMT as
**≈0.35–0.44**, not a single point.

ML-PMT finds **every expressible QuixBugs fault in the top 10**. The takeaway:
**on real-project (structural) faults SBFL wins; on expressible single-line
faults the mutation signal wins.** ML-PMT tracks the mutation signal but
carries prediction error.

### Where SBFL is weak: the diffuse-coverage benchmark

`diffuse/` + `scripts/evaluate_diffuse.py` provide a complementary benchmark in which every test covers the fault line (diffuse coverage), so coverage cannot discriminate the fault. There, the mutation signal dominates:

```
                              top1    mrr  rank   exam
ML-PMT (diffuse LOO)           1.0  1.000   1.0  0.102
MBFL-real                      0.8  0.840   1.8  0.169
SBFL-ochiai                    0.0  0.263   4.0  0.497
ML-PMT (trained on BugsInPy)   0.0  0.112   9.2  0.923
```

This shows the *mechanism* in a controlled setting: **when coverage cannot discriminate (every test hits the fault line), the mutation signal localizes the fault and SBFL does not.** It also shows the predicted model does not transfer across fault distributions without matching training data.

Caveat on the diffuse numbers: the modules were engineered so that, in most cases, only the fault line has a mutant that flips a failing test — so a perfect score there is partly an artifact of the construction. **The clean real-BugsInPy results do *not* reproduce this complementarity**: there SBFL is the best method overall (MRR 0.452–0.454) and the hybrid is worse than SBFL (0.407). This synthetic benchmark therefore illustrates a regime that the current real corpus does not contain, not a result that transfers.

---

## Project structure

```
target_model/        # synthetic NumPy Markowitz subject + oracle (smoke demo)
diffuse/             # diffuse-coverage benchmark modules (SBFL-weak setting)
mutation_engine/     # LibCST mutators (23 operator families) + generator
execution/           # subprocess pytest runner (+ coverage contexts); in-process runner
features/            # AST depth + parent-node extraction
ml_pmt/              # classifier, label derivation, grouped split, ranking, predict+rank
scripts/
├── mlpmt.py         # streamlined entry point (all modes)
├── build_bugs.py    # BugsInPy historical corpus builder
├── build_quixbugs.py    # QuixBugs corpus builder (JSON-test programs)
├── build_corpus.py  # synthetic corpus (smoke tests)
├── scan_bugs.py     # diagnostic: fault lines + mutability per bug
├── compare_models.py# model-configuration comparison
├── evaluate_baselines.py   # SBFL + real-MBFL comparison (full metrics table)
├── evaluate_quixbugs.py    # QuixBugs SBFL/MBFL/ML-PMT/hybrid evaluation
├── benchmark_time.py       # exact wall-clock timing per method
├── build_diffuse.py        # diffuse-coverage benchmark corpus
├── evaluate_diffuse.py     # SBFL vs MBFL/ML-PMT on the diffuse set
├── run_all.py              # full train→evaluate→benchmark pipeline
├── evaluate_localization.py# leave-one-bug-out metrics
├── evaluate_model.py       # pair metrics
├── train_model.py / localize.py / demo.py / run_tests.py
tests/               # test_model, test_scripts, test_upstream (29 tests)
data/                # generated pairs.csv + fault_labels.csv
benchmarks/          # BugsInPy framework + per-bug buggy/fixed checkouts + venvs
ML-PMT_part1.md       # full project spec (Part 1)
RESULTS_HISTORY_part1.md  # results history + changelog (Part 1)
pyproject.toml       # deps + pytest config
requirements.txt
```

Full design rationale and implementation details: [ML-PMT_part1.md](ML-PMT_part1.md).