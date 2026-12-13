# Part 1 — Changelog History (what we tried, and how it moved the scores)

This is the retrospective for **Part 1** of the project: the completed **39-bug
BugsInPy** corpus plus the **QuixBugs** benchmark. It complements
[`README_part1.md`](README_part1.md) (architecture/pipeline) and
[`RESULTS_HISTORY_part1.md`](RESULTS_HISTORY_part1.md) (chronological changelog).

Part 1 is archived here; active work continues in Part 2
([`../../README.md`](../../README.md), [`../RESULTS_HISTORY.md`](../RESULTS_HISTORY.md),
[`../CHANGELOG.md`](../CHANGELOG.md)).

---

## Final Part-1 setup

- **BugsInPy**: 39 bugs (7 tqdm · 16 thefuck · 16 black) · 236,013 test–mutant
  pairs · 78 source versions · **263 mutable fault lines** (311 raw minus 48
  blank/comment-only) · **10/39 expressible (26%)**. Built with a **19-operator**
  subset; the engine exposes **23** operator families.
- **QuixBugs**: 20 bugs · 51,855 pairs · 6,559 mutants · 44 fault lines ·
  **13/20 expressible (65%)**.
- **Evaluation**: leave-one-bug-out; every method ranks the same covered-line
  universe per fault file; metrics top-1/top-5/top-10, MRR, EXAM.
- **Model**: per-`(mutant, test)` gradient-boosted classifier over 7 features
  (`mutation_type`, `ast_depth`, `parent_node_type`, `test_covers_mutation`,
  `baseline_test_result`, `mutated_operator`, `replacement_operator`);
  Metallaxis-style line formula; optional learned two-stage line ranker.

---

## Timeline — what changed and its score impact

| Phase | Change | Effect on scores |
|---|---|---|
| v1–v4 | Initial corpus + pair model | Early numbers unreliable — several measurement bugs. |
| v5 | Coverage/file-path/empty-ranking fixes | Corrected artifacts (e.g. the "hybrid 0.758" was a bug); SBFL emerged strongest. |
| **v6** | **Clean corpus**: bug-related failing tests only (fail buggy ∧ pass fixed), clean fixed groups (0% failing), baseline once/version, randomized passing sample | **39 bugs, 10/39 expressible**; SBFL **0.452–0.454** best; ML-PMT **0.306**; MBFL-real 0.314; hybrid 0.407. |
| v7a | Operator expansion: OSW, VPM, ASW, bitwise ASR, `any`/`all` (→ 23 families) | +~4,300 mutants, **~0 fault-line flips**; BugsInPy **10 → 8/39** (budget dilution) — **reverted**. QuixBugs reached **13/20 expressible**. |
| v7b | Operator **weighting** (drop UOI/ATTR/OSW/VPM/ASW; boost SCP/ROOR/COR/CBR) | Same 10/39; **MRR 0.303** (negative) — reverted. |
| v7c | **QuixBugs** benchmark added (separate) | 13/20 expressible; **MBFL-real 0.585**, ML-PMT 0.353. Ranking flips vs BugsInPy. |
| v8 | QuixBugs full-pipeline rerun (reproducibility check) | Same corpus size; **~0.6% flaky mutant rows** → model-based methods move (ML-PMT **0.353 ↔ 0.443**); MBFL/SBFL stable. |
| v8 | Fault-label cleanup (drop blank/comment-only lines) | **311 → 263** lines; **all metrics unchanged** (those lines were never rankable). |
| **A1** | Expressibility-aligned analysis (restrict to faults a first-order mutant can express) | On expressible faults **MBFL-real wins on both** (0.785 / 0.756); ML-PMT two-stage **0.654 > SBFL 0.617** (BugsInPy); ML-PMT **0.550 > SBFL 0.533** (QuixBugs). |
| exp | Corpus expansion 39 → 49 bugs (tqdm 3,7 + thefuck 9,10,12,19–24) | **+1 expressible** (thefuck-21); ML-PMT expressible **0.535 → 0.447**; all-bugs 0.300 — **tried and reverted** (see below). |

---

## What did **not** help

- **Adding operators** — thousands of new mutants, almost no new fault-line
  flips; the extra volume also diluted the per-file budget (10 → 8/39).
- **Operator weighting** — no change in expressibility; MRR 0.303 vs 0.306.
- **Expanding within the same projects** — 10 new bugs added only +1 expressible
  (the one new expressible bug, `thefuck-21`, was hard for the predictor, so the
  expressible-subset ML-PMT score *dropped* 0.535 → 0.447). Reverted; checkpoints
  kept.

## What did help / matter

- **Measurement rigor (v5/v6)** — the single largest correction; earlier headline
  numbers were artifacts.
- **Two-stage line ranker** — 0.339 vs 0.306 (all bugs); 0.654 vs 0.535
  (expressible).
- **Expressibility-aligned framing** — shows the mutation signal wins *where the
  faults are expressible*, which is the honest way to read the benchmark.

---

## Key architecture decisions (and why)

- **LibCST mutation engine**, 23 families; the corpus was built with a 19-operator
  subset (the expanded set is QuixBugs-specific).
- **pytest + junitxml + coverage** per mutant in sandboxes; deterministic hash
  seed; flaky-cell guard (drop cells that disagree across runs).
- **Per-(mutant,test) classifier** → Metallaxis line formula (mean probability
  per test); optional **two-stage** line ranker.
- **Fault-agnostic sampling** (`stratified_floor`, stable seed) — no leakage of
  the fault into mutant selection.
- **Leave-one-bug-out** evaluation.
- **Caveat discovered**: line ranking is strongly **dominated by file size** (small
  files rank high regardless of signal).

---

## Final Part-1 results

### BugsInPy — all 39 bugs (10/39 expressible), LOO

| Model | Top-1 | Top-5 | MRR |
|---|---|---|---|
| SBFL-tarantula | 0.333 | 0.564 | **0.454** |
| SBFL-ochiai | 0.359 | 0.513 | 0.452 |
| Hybrid (SBFL+pred) | 0.282 | 0.513 | 0.407 |
| ML-PMT (two-stage) | 0.256 | 0.385 | 0.339 |
| MBFL-real | 0.256 | 0.359 | 0.314 |
| ML-PMT (predicted) | 0.231 | 0.333 | 0.306 |
| ML-PMT full-univ (2stg) | 0.231 | 0.359 | 0.303 |

### BugsInPy — expressible subset (10 bugs)

| Model | Top-1 | MRR |
|---|---|---|
| MBFL-real | 0.70 | **0.785** |
| ML-PMT (two-stage) | 0.50 | 0.654 |
| SBFL-ochiai | 0.50 | 0.617 |
| SBFL-tarantula | 0.40 | 0.600 |
| Hybrid | 0.40 | 0.569 |
| ML-PMT (predicted) | 0.40 | 0.535 |

### QuixBugs — 18 bugs with SBFL coverage (13/20 expressible)

| Model | Top-1 | Top-5 | Top-10 | MRR |
|---|---|---|---|---|
| MBFL-real | 0.389 | 0.833 | 0.889 | **0.585** |
| SBFL-ochiai | 0.222 | 0.778 | 0.889 | 0.449 |
| Hybrid | 0.222 | 0.833 | 0.889 | 0.443¹ |
| SBFL-tarantula | 0.167 | 0.778 | 0.889 | 0.408 |
| ML-PMT | 0.167 | 0.611 | 0.889 | 0.353¹ |

¹ Fresh full-pipeline rebuild: Hybrid 0.486, ML-PMT 0.443 (build-sensitive; see v8).

### QuixBugs — expressible subset (13)

| Model | Top-1 | Top-5 | Top-10 | MRR |
|---|---|---|---|---|
| MBFL-real | 0.538 | 1.000 | 1.000 | **0.756** |
| Hybrid | 0.385 | 0.923 | 1.000 | 0.603 |
| ML-PMT | 0.385 | 0.846 | 1.000 | 0.550 |
| SBFL-ochiai | 0.308 | 0.846 | 1.000 | 0.533 |
| SBFL-tarantula | 0.231 | 0.846 | 1.000 | 0.494 |

---

## Lessons carried into Part 2

1. **Expressibility-bound**: the benchmark determines whether MBFL can win. On
   structural BugsInPy faults SBFL wins; on expressible faults the mutation
   signal wins.
2. **Measurement rigor is paramount** — several early results were artifacts.
3. **Operator-side changes do not move BugsInPy** (26% expressible ceiling).
4. **Prediction error is the bottleneck**: ML-PMT reaches only 0.45–0.55 on
   expressible faults vs the 0.79 oracle (MBFL-real).
5. **File size dominates ranking** — a normalization/prior may help.

## What Part 2 must address

- **Benchmark alignment** with Metallaxis / MUSE / Defects4J.
- **Omission faults** (faults with no line in the buggy version).
- **Architectural improvements**: propagation/observability features,
  line-level learning-to-rank, learned SBFL fusion, calibration.
- **Corpus strategy**: larger aligned set without per-project porting pain.
