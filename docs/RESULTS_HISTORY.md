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

### P2.3 — Architecture experiments (Block 1) — *done*

Cheap ranking/prediction experiments on both corpora, overall + expressible
(bootstrap 95% CIs; n_expr = 10 BugsInPy / 13 QuixBugs). Script:
`scripts/experiment_block1.py` (plus `experiment_repair_model.py`,
`experiment_fusion.py`, `experiment_two_stage_features.py`).

**BugsInPy — all MRR / expr MRR**

| Method | all MRR | expr MRR |
|---|---|---|
| mean (current) | 0.306 [0.184,0.438] | 0.535 [0.272,0.768] |
| max aggregation | 0.338 [0.215,0.468] | 0.541 [0.296,0.772] |
| soft-OR aggregation | 0.318 [0.203,0.443] | 0.591 [0.310,0.831] |
| top2 aggregation | 0.338 [0.215,0.468] | 0.541 [0.296,0.772] |
| median aggregation | 0.287 | 0.535 |
| calibration sigmoid | 0.327 [0.205,0.464] | 0.604 [0.345,0.850] |
| calibration isotonic | 0.285 | 0.534 |
| repair C (failtrain+failonly) | 0.302 | 0.641 [0.344,0.902] |
| repair B (full+failonly) | 0.280 | 0.478 |
| two-stage (old-13 features) | 0.322 | — |
| learned SBFL fusion (mean-w0.4) | 0.365 | 0.617 |

**QuixBugs — all MRR / expr MRR**

| Method | all MRR | expr MRR |
|---|---|---|
| mean (current) | 0.474 [0.320,0.632] | 0.550 [0.351,0.753] |
| max aggregation | 0.479 [0.324,0.639] | 0.563 [0.366,0.764] |
| soft-OR aggregation | 0.478 [0.322,0.637] | 0.572 [0.372,0.763] |
| top2 aggregation | 0.476 | 0.565 |
| median aggregation | 0.410 | 0.444 |
| calibration sigmoid | 0.392 | 0.373 |
| calibration isotonic | 0.403 | 0.450 |
| repair C (failtrain+failonly) | 0.376 | 0.455 |
| repair B (full+failonly) | 0.368 | 0.388 |

**Findings:**
- **No cheap ranking-layer change is robust across both corpora.** CIs are wide
  (n_expr = 10 / 13) and several gains **reverse sign**: sigmoid calibration and
  repair-C help BugsInPy but hurt QuixBugs.
- The only consistently positive (small) change is **soft-OR aggregation**
  (BugsInPy expr 0.535→0.591; QuixBugs expr 0.550→0.572).
- Learned SBFL fusion (best mean-w0.4): BugsInPy 0.365 all / 0.617 expr — below
  the existing Hybrid (0.407 all), above ML-PMT on expressible.
- Two-stage old-13: 0.322 all (within CI). New-18 features blocked (the 5 extra
  features are not produced by `line_aggregates`).
- **Conclusion:** ranker tweaks are not the lever; prediction error needs new
  *signal* (C1 propagation/observability). Proceed to Blocks 2–4.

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
| P2.3 | Architecture experiments (Block 1) | **done** | no robust cheap lift; soft-OR best; C1 needed |
| P2.4 | Corpus expansion 39→49 | tried/reverted | +1 expressible; ML-PMT expr 0.447 |
