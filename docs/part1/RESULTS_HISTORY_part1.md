# Results History & Changelog

This file records how ML-PMT's methodology, corpus, and results evolved, so
older numbers are preserved in context rather than overwritten. Each section
lists the corpus, the pipeline change, and the leave-one-bug-out results at
that point. The README always reflects the **current** version (v8).

Metrics: `top-1`, `top-5`, `top-10`, `MRR` (mean reciprocal rank), `EXAM`
(fraction of candidate lines inspected). Expressible = faults with at least one
mutant that flips a *failing* test.

---

## v8 — QuixBugs full-pipeline rerun (current)

**Change:** full-pipeline rerun from a clean build.

Re-ran QuixBugs end-to-end from scratch (`build_quixbugs.py` →
`evaluate_quixbugs.py`) to check reproducibility: **5m52s build + 12s eval ≈ 6
min**. The corpus reproduced at the same size — 20 bugs · 51,855 pairs · 6,559
mutants · 44 fault lines · **13/20 expressible (65%)** — but not byte-identically:
~0.6% of rows differ (`outcome_changed` 321, `test_covers_mutation` 249; source,
mutants, features and fault labels are identical). The flips are on
complexity-changing mutants near the 0.2 s per-test timeout, so MBFL-real and
SBFL are stable while the model-based methods move.

**Aggregate (18 bugs with SBFL coverage, fresh build):**

| Method | Top-1 | Top-5 | Top-10 | MRR |
|---|---|---|---|---|
| MBFL-real | 0.389 | 0.833 | 0.889 | **0.585** |
| Hybrid | 0.278 | 0.833 | 0.889 | 0.486 |
| SBFL-ochiai | 0.222 | 0.778 | 0.889 | 0.449 |
| ML-PMT | 0.278 | 0.722 | 0.889 | 0.443 |
| SBFL-tarantula | 0.167 | 0.778 | 0.889 | 0.408 |

ML-PMT over all 20 bugs: MRR 0.474, top-10 0.90; expressible subset (13):
MRR 0.550, top-10 **1.00**.

**Reproducibility.** The earlier build of the same corpus (the v7 artifact) gave
ML-PMT **0.353** / Hybrid 0.443 / expressible-subset 0.427 on the same code. The
spread (ML-PMT ≈0.35–0.44 aggregate) is entirely the ~0.6% flaky mutant
outcomes, not a code change; MBFL-real (0.585) and SBFL (0.408–0.449) are
identical across builds. A single stable number needs the per-test timeout made
deterministic (pending).

**Inference cost** (measured, model pre-trained; per QuixBugs bug): SBFL ~0.05 s,
ML-PMT ~1.7 s, MBFL-real ~5.6 s mean / 1.5 s median. QuixBugs runs mutants
in-process, so MBFL-real is far cheaper than on BugsInPy and ML-PMT's cost
advantage largely disappears (its time is dominated by feature extraction).

**Corrections & cleanup.** The engine exposes **23 operator families** (v7
under-counted it as 22; the BugsInPy corpus observed 19 of them). The BugsInPy
fault labels also drop **48 blank/comment-only lines** that no operator can
mutate — **311 → 263 mutable fault lines** — which leaves every model/ranking
metric and all 236,013 pairs unchanged (the removed lines were never rankable).

---

## v7 — QuixBugs benchmark + operator expansion

**Commits:** `32e7515` (gap operators) · `0f5a177` (QuixBugs builder) ·
`evaluate_quixbugs.py`

### Operator expansion (5 gap operators)

The 19-operator set could not express many single-line faults. Added:
- **OSW** — operand swap (`a op b` → `b op a`; `x < y` → `y < x`).
- **VPM** — variable ±1 in call arguments, subscript indices, slice bounds.
- **ASW** — attribute-name swap with a same-suffix sibling
  (`x.outgoing_nodes` → `x.incoming_nodes`).
- **ASR** extended with bitwise augmented assignment (`&= |= ^= <<= >>=`).
- **FCS** extended with `any`↔`all`, `min`↔`max`.

Now **23 operator families**. On QuixBugs these raised expressibility from
~7/41 to **15/41** by repair-mutant existence (and 13/20 measured).

**BugsInPy rebuild with the new operators (negative).** Rebuilding the BugsInPy
corpus with all 22 operators added ~4,300 mutants (OSW 4,029 · VPM 9,171 ·
ASW 3,535) but almost **no fault-line flips** (OSW 1 · VPM 0 · ASW 0). The extra
mutant volume also diluted the per-file budget enough to *drop* expressibility
from **10/39 to 8/39** (tqdm-2/4 lost their expressing mutants). The BugsInPy
corpus therefore **stays at the v6 (19-operator) artifact**; the operator
expansion is **QuixBugs-specific**. To reproduce the BugsInPy corpus with the
current code, build with
`MLPMT_OPERATOR_WEIGHTS="OSW:0,VPM:0,ASW:0"`. This reinforces the thesis:
real-project faults are structural, and single-line operators neither express
them nor help by being added.

**Operator weighting (also negative).** A second rebuild excluded the new
operators *and* the two that express zero fault lines (UOI, ATTR), while
boosting the impactful ones (SCP·ROOR·COR·CBR ×3):
`MLPMT_OPERATOR_WEIGHTS="OSW:0,VPM:0,ASW:0,UOI:0,ATTR:0,SCP:3,ROOR:3,COR:3,CBR:3"`.
It restored tqdm-2/4 (lost by the uniform rebuild) but produced the **same
10/39 expressible** and **MRR 0.303 vs 0.306** — no gain. So *no operator-side
change* (adding, dropping, or reweighting) moves BugsInPy: the 29 structural
faults have no expressing operator at any weight. The BugsInPy corpus stays at
v6.

### QuixBugs benchmark (separate from BugsInPy, not merged)

QuixBugs is an independent benchmark of ~40 small programs with **single-line
bugs from the Quixey Challenge** — real programmer mistakes, *not* synthetic
mutations, but in tiny algorithmic programs (not real-project complexity).
Built by `scripts/build_quixbugs.py` (JSON-test programs; per-test timeouts;
generator/Node-based tests skipped).

**Corpus:** 20 JSON-testable bugs · 51,855 pairs · 44 fault lines ·
**13/20 expressible (65%)**.

**Aggregate (18 bugs with SBFL coverage):**

| Method | Top-1 | Top-5 | Top-10 | MRR |
|---|---|---|---|---|
| MBFL-real | 0.389 | 0.833 | 0.889 | **0.585** |
| SBFL-ochiai | 0.222 | 0.778 | 0.889 | 0.449 |
| Hybrid | 0.222 | 0.833 | 0.889 | 0.443 |
| SBFL-tarantula | 0.167 | 0.778 | 0.889 | 0.408 |
| ML-PMT | 0.167 | 0.611 | 0.889 | 0.353 |

ML-PMT over all 20 bugs: MRR 0.418, top-10 0.90; expressible subset (13):
MRR 0.427, top-10 **1.00**. (Two generator-based programs — `flatten`,
`kheapsort` — produced no coverage, so SBFL is over 18 bugs; all methods share
that 18-bug set for a fair comparison.)

### BugsInPy vs QuixBugs — the expressibility story

| | BugsInPy (real projects) | QuixBugs (real single-line) |
|---|---|---|
| Bugs | 39 | 20 |
| Expressible | 10 (26%) | **13 (65%)** |
| Best method | **SBFL** (0.452) | **MBFL-real** (0.585) |
| ML-PMT | 0.306 | 0.353–0.418 |

The method ranking **flips with expressibility**: on structural real-project
faults SBFL wins; on expressible single-line faults the mutation signal (real
MBFL) wins. ML-PMT tracks the mutation signal but carries prediction error.
This is the project's core result, now demonstrated on two contrasting real-bug
benchmarks.

---

## v6 — Clean corpus build

**Commits:** `6c72677` (clean corpus) · `000fcc2` (evaluation NaN/benchmark
fixes)

**Changes:**
- **Bug-related tests only:** a test is kept only if it fails on the buggy
  version *and passes on the fixed version*. Environment/version-dependent
  failures (e.g. `test_python37` on 3.11) are excluded. `black-21` was dropped
  entirely (no bug-related failing test).
- **Clean fixed groups:** the fixed versions now have **0% failing** baseline
  tests (was 15.9%; black was 38.9%), so they are genuine clean training groups.
- **Baseline once per version** (not per fault file): removes flaky-baseline
  inconsistencies across multi-file bugs (was 2 cases).
- **Randomized passing sample** instead of the first 6 in junitxml order.

**Corpus:** 39 bugs (7 tqdm · 16 thefuck · 16 black) · 236,013 pairs · 78 source
versions · 311 fault lines · **10/39 expressible**.

**Aggregate (39 bugs, leave-one-bug-out):**

| Method | Top-1 | Top-5 | MRR |
|---|---|---|---|
| SBFL-tarantula | 0.333 | 0.564 | **0.454** |
| SBFL-ochiai | 0.359 | 0.513 | **0.452** |
| Hybrid (SBFL+pred) | 0.282 | 0.513 | 0.407 |
| ML-PMT (two-stage) | 0.256 | 0.385 | 0.339 |
| MBFL-real (Metallaxis) | 0.256 | 0.359 | 0.314 |
| ML-PMT (predicted) | 0.231 | 0.333 | 0.306 |
| ML-PMT full-univ (2stg) | 0.231 | 0.359 | 0.303 |

**Expressible subset (10/39):**

| Method | Top-1 | MRR |
|---|---|---|
| MBFL-real | 0.70 | **0.785** |
| ML-PMT (two-stage) | 0.50 | 0.654 |
| SBFL-ochiai | 0.50 | 0.617 |
| SBFL-tarantula | 0.40 | 0.600 |
| Hybrid (SBFL+pred) | 0.40 | 0.569 |
| ML-PMT (predicted) | 0.40 | 0.535 |

**Pair model:** ROC AUC 0.828 · average precision 0.474 · Brier 0.123.

### Findings (now that all measurement bugs are fixed)

- **SBFL is the best method overall** (0.452–0.454). The **hybrid is worse than
  SBFL** (0.407): fusing a weak mutation signal by `max` displaces
  coverage-ranked lines.
- **On expressible bugs, real MBFL wins** (0.785), and ML-PMT two-stage (0.654)
  beats SBFL (0.617) — the mutation signal only helps where a fault is
  expressible.
- **ML-PMT is a fast approximation**, not a standalone winner. The original
  "hybrid 0.758 / SBFL 0.507 / ML-PMT 0.297" ordering was an artifact of the
  coverage-collection and file-path bugs (v5).
- The "complementarity / diffuse-coverage" narrative is **not supported** by
  the clean results.

**Benchmark caveat:** `benchmark_time.py` executes only 60 mutants per bug, so
it reports MBFL ≈ ML-PMT (60.6 s vs 68.9 s); the full-corpus cost (≈275 mutant
runs/bug) is where ML-PMT's ~2-test-run inference is far cheaper.

---

## v5 — Coverage-collection fix

**Commits:** `e0e1b05` (coverage fix + repaired corpus) · `2f372f4`
(coverage-guided sampling option) · `1ab8646` (experiment scripts)

### The bug (critical)

`coverage_by_test_file` passed `--cov=black,blib2to3` as a single comma-joined
argument. `coverage` parses that as **one module literally named
`"black,blib2to3"`** and silently collects nothing. Black (17/40 bugs, ~40% of
rows) therefore had `test_covers_mutation = 0` for **every** row and an **empty
SBFL spectrum**.

Two evaluation flaws compounded it:
- An empty spectrum made `rank_metrics` return `rank = len+1 = 1` — a false
  "found" — so black scored **perfect** for SBFL and hybrid.
- SBFL rankings carried **absolute** file paths while fault labels use relative
  paths, so non-black bugs never matched and scored "not found".

**Fix:** one `--cov` flag per package (`--cov=black --cov=blib2to3`), plus
line-only matching (drop the absolute `file` column, as the hybrid path already
did). Black `test_covers_mutation` was repaired in place (0.000 → 0.117) with one
coverage run per version — no mutant re-execution.

### Corrected results (40 bugs, leave-one-bug-out)

| Method | Top-1 | Top-5 | MRR |
|---|---|---|---|
| **Fusion: weighted mean, α=0.4 mutation** | **0.30** | **0.40** | **0.356** |
| SBFL (ochiai) | 0.28 | 0.38 | 0.340 |
| Hybrid (fixed `max` fusion, current) | 0.25 | 0.38 | 0.327 |
| ML-PMT (mutation only) | 0.25 | 0.35 | 0.305 |

The previously reported **hybrid 0.758 / SBFL 0.507 were artifacts** of the two
bugs above. The real numbers are all ~0.30–0.36. The fixed `max()` hybrid
(0.327) is actually *worse* than SBFL alone (0.340). A **weighted mean fusion**
(mean mutant collapse, α≈0.3–0.4 on the normalized mutation score) reaches
**0.356** — the best measured, a modest but real +0.029 over the current hybrid.

### Expressible subset (10 bugs) — complementarity claim does not hold

| Method | Top-1 | MRR |
|---|---|---|
| Fusion (weighted mean) | 0.50 | 0.615 |
| SBFL (ochiai) | 0.50 | 0.613 |
| Hybrid (`max`) | 0.40 | 0.563 |
| ML-PMT (mutation only) | 0.40 | 0.473 |

Contrary to the earlier (buggy) reading, **SBFL is competitive even on
expressible bugs**. ML-PMT wins on the two tqdm bugs (ranks 72/139 vs SBFL's
182/272) but loses on the thefuck bugs (SBFL ranks 1–2 vs ML-PMT 4–12). The v4
size/coverage-diffusion split was computed with the buggy SBFL and is **not
reproduced here** — treat the "diffuse → mutation, discriminative → SBFL"
narrative as provisional until re-run against fixed coverage.

### Explored and rejected (v5)

| Change | Layer | Result |
|---|---|---|
| Repair-signal training (failing-only rows / drop the passing term) | pair model | MRR 0.306 → 0.232–0.276 (worse) |
| Coverage-guided mutant sampling (`MLPMT_SAMPLE_MODE=coverage_floor`) | sampling | MRR 0.306 → 0.284 (worse); gained 2 fault lines, lost 6 |
| Fixed `max()` SBFL+mutation fusion | fusion | 0.327 (worse than SBFL 0.340) |

Consistent lesson: the mutation signal is **expressibility-bounded** (only
~10/40 bugs have a flipping mutant), and most unreachable fault lines are not
even covered by a failing test — so sampling or fusion cannot manufacture a
signal the operators cannot express.

### Engineering

- `build_bugs.py` now **checkpoints each version task**
  (`benchmarks/work/_checkpoints/<mode>/`); a crash or restart resumes instead
  of losing hours, and `--fresh` forces a clean rebuild.
- Baseline/coverage runs retry transient failures — a single 300 s timeout under
  parallel load previously aborted an entire multi-hour build.

---

## v4 — Mean aggregation

**Commits:** `fed475e` (sampling fix) · `6b7464d` (mean aggregation)

**Changes since v3:**
- `rank_suspicious_lines` collapses multiple mutants per line with **mean**
  instead of `max`; the max-over-mutants aggregation was over-inflating every
  line under dense sampling (one spurious high prediction dominated), diluting
  the fault line's contrast.

**Corpus:** 38 bugs (7 tqdm · 14 thefuck · 17 black) · 281,134 pairs · 76 source
versions · 306 fault lines · 18 operators · **8/38 expressible**.

**Aggregate (38 bugs, leave-one-bug-out):**

| Method | Top-1 | Top-5 | Top-10 | MRR | EXAM |
|---|---|---|---|---|---|
| Hybrid (SBFL+pred) | 0.684 | 0.816 | 0.842 | **0.758** | 0.595 |
| SBFL (ochiai/tarantula) | 0.447 | 0.579 | 0.711 | 0.507 | 1.074 |
| ML-PMT (predicted) | 0.263 | 0.289 | 0.447 | 0.297 | 0.456 |
| ML-PMT (two-stage) | 0.211 | 0.368 | 0.421 | 0.291 | 0.450 |
| ML-PMT full-univ (2stg) | 0.184 | 0.421 | 0.474 | 0.295 | 0.444 |
| MBFL-real (Metallaxis) | 0.184 | 0.395 | 0.421 | 0.264 | 0.482 |

**Expressible subset (8 bugs):** MBFL-real 0.716 (top-1 0.625) · Hybrid 0.564 ·
ML-PMT (predicted) **0.538 (top-1 0.500)** · ML-PMT (two-stage) 0.392 · SBFL 0.141.

**Pair model:** ROC AUC 0.891 · average precision 0.585 · Brier 0.171.

### Size / coverage-diffusion analysis (the headline finding)

The methods are **complementary across coverage diffusion**, not just size:

| | ML-PMT | MBFL | SBFL | Hybrid |
|---|---|---|---|---|
| Small (<500 LOC, n=16) | **0.669** | 0.531 | 0.203 | **0.789** |
| Large (≥500 LOC, n=22) | 0.026 | 0.070 | **0.728** | **0.736** |

De-confounded by a direct coverage-diffusion measure (fraction of the fault
file covered by ≥1 failing test):

| | ML-PMT | SBFL | Hybrid |
|---|---|---|---|
| Discriminative coverage | 0.081 | **0.901** | **0.952** |
| Diffuse coverage | **0.513** | 0.113 | **0.565** |

**Interpretation:** mutation-based FL wins when failing-test coverage is
*diffuse* (most of the file is hit, so coverage can't discriminate); SBFL wins
when coverage is *discriminative* (a thin slice is hit). The hybrid dominates
both regimes — which is why it is the best overall method.

---

## v3 — Sampling fix + tqdm cap

**Commit:** `fed475e`

**Changes:**
- `generate_mutants` kept only the **first** replacement per mutation candidate
  (`break`), so a string literal's flipping variant (e.g. `drop_first`) was
  generated then discarded in favor of `empty`. Replaced with a depth
  round-robin that emits one mutant per line first, then all variants.
- `tqdm` mutant cap 300 → 400 (so `tqdm-4`'s fault at line 323 is covered).
- Also: skip non-`str` literals (`bytes` fix), `only_lines=` diagnostic filter.

**Corpus:** 281,134 pairs (up from 220,522) · **expressibility 5 → 8**
(newly expressible: thefuck-25/26/29, tqdm-4).

**Aggregate (38 bugs):** Hybrid 0.758 · SBFL 0.507 · ML-PMT (predicted) 0.269 ·
ML-PMT (two-stage) 0.291 · ML-PMT full-univ 0.295 · MBFL-real 0.264.

**Expressible subset (8):** MBFL-real 0.716 (top-1 0.625) · ML-PMT (predicted) 0.477.

Note: expressibility rose, but the max-formula MRR *dropped* (0.343 → 0.269)
because denser sampling inflated the max-over-mutants aggregation — the exact
problem fixed in v4.

---

## v2 — Scale-up, reselection, and the honest reset

**Commits:** `d9b225e` · `574987b` · `ca6839e` · `ad2b2f6` · `94bea7f` ·
`22a03f7` · `2d511f1` · `c32247c`

**Changes:**
- Expanded 32 → **38 bugs** (added tqdm-6/8, thefuck-29/31, black-9/20).
- Operators 10 → **18** (added UOI, LVR, SCP, ATTR, CDR, RTR, ARC, EXM, SVR, BOR;
  dropped TSM, FCS).
- **Reselection:** `select_tests` now keeps the **full actually-failing set**
  (was the single `run_test.sh` target → F=1, which collapsed Metallaxis
  `f_killed` to {0,1} and flattered every number). This is the biggest reason
  SBFL dropped below.
- **Leak removed:** sampling made fault-agnostic; the old fault-prioritizing
  sampler had leaked fault-line info into `n_mutants`, inflating the two-stage.
- Memory-safe runner (1 GB/child `RLIMIT_AS`), evidence-based tie-break,
  file-aware fault matching, B1a/B1b metrics.

**Corpus:** 220,522 pairs · 76 versions · 306 fault lines · 5 expressible.

**Aggregate (38 bugs):** Hybrid 0.758 · SBFL 0.507 · ML-PMT (predicted) 0.343 ·
ML-PMT (two-stage) 0.302 · ML-PMT full-univ 0.295 · MBFL-real 0.236.

**Expressible subset (5):** MBFL-real 0.607 · Hybrid 0.601 · ML-PMT 0.514 ·
SBFL 0.314.

> ⚠️ The v1 → v2 drop (e.g. SBFL 0.834 → 0.507) is a **methodology change, not
> a regression**: the full failing-test universe is larger and more honest.
> Numbers are not comparable across v1 and v2+.

---

## v1 — Initial release

**Commits:** `8243fa4` · `e6ebd4f`

**Corpus:** 32 bugs · ~25,500 pairs · 296 fault lines · 10 operators (MOR, ROOR,
COR, ASR, LCR, NOTR, AAR, INX, TSM, FCS).

**Aggregate (32 bugs):** SBFL 0.834 (top-1 0.750) · Hybrid 0.801 · ML-PMT
(two-stage) 0.689 · ML-PMT (max formula) 0.536 · MBFL-real 0.405.

**Pair model:** ROC AUC ≈ 0.85 · average precision ≈ 0.39.

> These numbers were **flattered** by the F=1 test selection and the
> fault-prioritizing sampler leak, both removed in v2.

---

## Explored and rejected (documented for completeness)

These changes were implemented, measured, and **reverted** because they made
localization worse — the pair model and ranker features were already adequate.

| Change | Layer | Result |
|---|---|---|
| Probability calibration (Platt / isotonic) | pair model | ECE 0.209 → 0.023, but max-formula MRR 0.297 → 0.276 (overconfidence was functional for the soft-sum score) |
| Coverage-depth features (`n_*_covering`) | pair model | best MRR 0.297 → 0.282 (redundant with per-pair `test_covers_mutation`) |
| Richer line features (prob-distribution stats, operator diversity) | two-stage ranker | MRR 0.309 → 0.295 |

The consistent pattern: **the model was not the bottleneck** — expressibility
(black's algorithmic faults) and the ranking aggregation were. The one win was
the ranking-layer `mean` aggregation (v4).

---

## Cost / reproducibility notes

- Corpus build: ~7-8 h on 8 cores / 14 GB RAM (4 workers); embarrassingly
  parallel, scales ~linearly with worker count (RAM-bound).
- `data/pairs.csv` and `data/fault_labels.csv` are committed; `benchmarks/`
  (BugsInPy checkouts + venvs) is gitignored and regenerated by
  `scripts/setup_benchmark.py`.
- Reproduce: `scripts/setup_benchmark.py --build`, then `scripts/run_all.py`.
