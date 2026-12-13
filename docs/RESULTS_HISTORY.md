# Results History — Part 2

This file records Part-2 experiments and results as they land. The Part-1
history (v1–v8, the 39-bug BugsInPy corpus and the QuixBugs benchmark) is
preserved at [`part1/RESULTS_HISTORY_part1.md`](part1/RESULTS_HISTORY_part1.md);
the Part-1 retrospective is at [`part1/CHANGELOG_HISTORY.md`](part1/CHANGELOG_HISTORY.md).
The roadmap of upcoming changes is at [`CHANGELOG.md`](CHANGELOG.md).

Metrics: `top-1`, `top-5`, `top-10`, `MRR`, `EXAM`. **Expressible** = faults with
at least one first-order mutant on a fault line that flips a failing test.

---

## Baseline carried from Part 1

**BugsInPy** — 39 bugs · 263 mutable fault lines · 10/39 expressible (26%):

| Model | Top-1 | Top-5 | MRR |
|---|---|---|---|
| SBFL-tarantula | 0.333 | 0.564 | **0.454** |
| SBFL-ochiai | 0.359 | 0.513 | 0.452 |
| Hybrid | 0.282 | 0.513 | 0.407 |
| ML-PMT (two-stage) | 0.256 | 0.385 | 0.339 |
| MBFL-real | 0.256 | 0.359 | 0.314 |
| ML-PMT (predicted) | 0.231 | 0.333 | 0.306 |

**BugsInPy expressible** (10): MBFL-real 0.785 · ML-PMT two-stage 0.654 ·
SBFL-ochiai 0.617 · SBFL-tarantula 0.600 · Hybrid 0.569 · ML-PMT 0.535.

**QuixBugs** — 20 bugs · 13/20 expressible (65%); **QuixBugs expressible** (13):
MBFL-real 0.756 · Hybrid 0.603 · ML-PMT 0.550 · SBFL-ochiai 0.533 ·
SBFL-tarantula 0.494.

---

## Part-2 experiment log

### P2.0 — Expressibility-aligned baseline (A1) — *done*

Restricted evaluation to faults a first-order mutant can express (the fair
comparison the Part-1 benchmark lacked). On these subsets the **mutation signal
wins on both benchmarks**, and ML-PMT's best variant beats SBFL:

- BugsInPy expressible: MBFL-real **0.785**, ML-PMT two-stage **0.654** >
  SBFL-ochiai 0.617.
- QuixBugs expressible: MBFL-real **0.756**, ML-PMT **0.550** > SBFL-ochiai 0.533.

Interpretation: benchmark alignment is what unlocks the method; the residual gap
to MBFL-real is **prediction error**, not the signal.

### P2.1 — Benchmark alignment (Metallaxis / MUSE / Defects4J) — *planned*

Port the pipeline to the target language(s) and reproduce the Metallaxis/MUSE
subjects (and/or Defects4J), then compare SBFL vs Metallaxis vs MUSE vs ML-PMT on
the same faults and metric, plus execution cost. See [`CHANGELOG.md`](CHANGELOG.md).

### P2.2 — Omission faults — *planned*

Define/mine omission faults (fix only adds code), rank insertion points/gaps,
add insertion operators, and learn a missing-statement predictor. First data
point from Part 1: `tqdm-3` has a failing test but **no removed code line**
(pure omission) and was dropped for having no fault line.

### P2.3 — Architecture improvements — *planned*

Propagation/observability features (reachability → infection → propagation),
line-level learning-to-rank, learned SBFL fusion, aggregation/calibration.

### P2.4 — Corpus expansion 39 → 49 — *tried, reverted*

Added 10 excluded-but-viable bugs from the already-provisioned projects
(tqdm 3,7; thefuck 9,10,12,19–24). Built incrementally (checkpoints) in ~67 min:
**275,675 pairs · 98 versions · 333 fault lines · 11/49 expressible (22%)**.

| Corpus | bugs | expressible | MBFL-real (expr) | ML-PMT (expr) | ML-PMT (all) |
|---|---|---|---|---|---|
| 39 (v6) | 39 | 10 (26%) | 0.785 | 0.535 | 0.306 |
| 49 (expanded) | 49 | 11 (22%) | 0.791 | **0.447** | 0.300 |

The expansion added only **+1 expressible** bug (`thefuck-21`), which was hard
for the predictor, so ML-PMT's expressible score *dropped*. Conclusion: expanding
within the same projects does not raise the score; the bottleneck is prediction.
Reverted to the 39-bug corpus; expansion checkpoints retained for later reuse.

---

## Status board

| ID | Experiment | Status | Result |
|---|---|---|---|
| P2.0 | Expressibility-aligned baseline (A1) | done | MBFL-real wins; ML-PMT two-stage > SBFL |
| P2.1 | Benchmark alignment (Metallaxis/MUSE/Defects4J) | planned | — |
| P2.2 | Omission faults | planned | — |
| P2.3 | Architecture (propagation, LTR, fusion) | planned | — |
| P2.4 | Corpus expansion 39→49 | tried/reverted | +1 expressible; ML-PMT expr 0.447 |
