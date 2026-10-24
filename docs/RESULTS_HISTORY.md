# Results History & Changelog

This file records how ML-PMT's methodology, corpus, and results evolved, so
older numbers are preserved in context rather than overwritten. Each section
lists the corpus, the pipeline change, and the leave-one-bug-out results at
that point. The README always reflects the **current** version (v4).

Metrics: `top-1`, `top-5`, `top-10`, `MRR` (mean reciprocal rank), `EXAM`
(fraction of candidate lines inspected). Expressible = faults with at least one
mutant that flips a *failing* test.

---

## v4 — Mean aggregation (current)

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
