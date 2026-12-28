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
| MBFL-real (Metallaxis) | 0.21 | 0.36 | 0.274 |
| MBFL-real (MUSE) | 0.18 | 0.36 | 0.254 |
| ML-PMT (predicted) | 0.231 | 0.333 | 0.305 |

**BugsInPy expressible** (10): MBFL-real 0.785 · MUSE 0.705 · ML-PMT two-stage 0.654 ·
SBFL-ochiai 0.617 · SBFL-tarantula 0.600 · Hybrid 0.569 · ML-PMT 0.535.

> Corrected for the global rank-order fix (P2.6); the Part-1 archive reports
> MBFL-real 0.314 under the old file-first ordering (expressible unaffected).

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

### P2.1 — Benchmark de-risk: Defects4J spec + expressibility (Block 3) — *A0 done; port planned*

Spec: [`DEFECTS4J_REPLICATION_SPEC.md`](DEFECTS4J_REPLICATION_SPEC.md) —
protocols for MUSE (5 SIR C programs, 14 faulty versions; Proteum; mean score;
statements examined / EXAM / LIL), Metallaxis (Siemens 131 faults + 40 larger
SIR; max score; cumulative score; mutant-faults), and Defects4J v2.0.0
(854 active bugs / 17 projects; src+test patches; JUnit; JDK 8/11; Major/PIT).

**Defects4J metadata estimate** (`mlpmt.py d4j-estimate`;
`artifacts/defects4j_expressibility.csv`; **corrected for patch direction in
P2.8** — Defects4J `src.patch` is reverse, fixed -> buggy):
- shape: structural 321 (38%) · **local_edit 285 (33%)** · pure_add 248 (29%)
- classification: pure_add 248 · net_insertion 327 · balanced 201 · net_removal 78
- a changed/removed buggy code line exists in **606/854 (71%)** and carries a
  mutable token in **591/854 (69%)**;
  categories: call 532 · operator 326 · literal 294 · guard 266 · assignment 257
- literature anchors: coupling **80.7%** (Pitest+Major, ICSTW'22), strongly
  coupled **51.0%** (2023), both MBFL assertions **30.9%** (2025), ~10%
  non-mutatable statements (2016/17).

**Decision:** Defects4J is plausibly **~33–80% first-order expressible** (vs
BugsInPy-Python **26%**) → the Java port is justified, gated on a 1–2 bug Java
spike (checkout → compile → mutants → JUnit → coverage). No heavy Java build
on the laptop.

### P2.2 — Omission-fault mining (Block 2) — *done*

Script: `scripts/mine_omission_faults.py` (`mlpmt.py omission`). Diffs each
bug's buggy vs fixed source (code lines only; comments/strings ignored), types
added code via the fixed file's AST, and records insertion-point gaps (buggy
line before which code is inserted). Output: `artifacts/omission_faults.csv`
(82 rows: 62 BugsInPy + 20 QuixBugs).

**BugsInPy** (62 analysed; 2 skipped — missing checkouts `thefuck-18`,
`black-14`):
- classification: net_insertion 31 · balanced 21 · net_removal 7 · pure_add 2
  (`tqdm-3`, `black-19`) · no_code_change 1.
- **omission-like (pure_add or net_insertion): 33/62**; omission kinds:
  guard 19 · function 8 · control 3 · return 2 · call 1.
- in the 39-bug corpus: **20 omission-like, 5 expressible** (`tqdm-4`,
  `thefuck-13`, `thefuck-26`, `thefuck-30`, `black-13`); 13 omission-like bugs
  are outside the corpus; 41 insertion gaps across 16 bugs.

**QuixBugs** (20 bugs): balanced 17 · pure_add 2 (`rpn_eval`,
`shunting_yard`) · net_insertion 1 (`max_sublist_sum`); **3/20 omission-like**,
all in corpus, **1 expressible** (`max_sublist_sum`); 2 insertion gaps.

**Takeaway:** omission-like fixes are common (33/62 BugsInPy) but mostly
**non-expressible** by the current first-order operators (5/20 in-corpus
omission-like are expressible). Pure omissions (`tqdm-3`, `black-19`) have no
fault line at all. Next (B1–B3): gap ranking, insertion operators, omission
predictor.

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

### P2.5 — Config lock-in: MUSE baseline + new-18 two-stage features — *done*

**MUSE baseline added** (`muse_ranking` in `scripts/evaluate_baselines.py`):
`Muse_T(m) = (F^k - P^k·ΣF/ΣP)/|F|` (`F^k` = fail→pass, `P^k` = pass→fail),
line = mean over mutants. Wired into `evaluate_baselines.py` and
`evaluate_quixbugs.py`; tests added.

| BugsInPy (39; 10 expr) | all MRR | top1 | expr MRR | expr top1 |
|---|---|---|---|---|
| Metallaxis (MBFL-real) | 0.274 | 0.21 | 0.785 | 0.70 |
| **MUSE** | 0.254 | 0.18 | 0.705 | 0.60 |
| ML-PMT (predicted) | 0.305 | 0.23 | 0.535 | 0.40 |

| QuixBugs (20; 13 expr) | all MRR | top1 | expr MRR | expr top1 |
|---|---|---|---|---|
| Metallaxis | 0.553 | 0.35 | 0.756 | 0.54 |
| **MUSE** | 0.566 | 0.40 | 0.769 | 0.62 |
| ML-PMT | 0.474 | 0.30 | 0.550 | 0.38 |

(`evaluate_quixbugs.py` 18-coverage aggregate: MUSE 0.599 · MBFL-real 0.585 ·
Hybrid 0.486 · SBFL-ochiai 0.449 · ML-PMT 0.443 · Tarantula 0.408.)
BugsInPy: Metallaxis > MUSE (stricter kill); QuixBugs: MUSE slightly ahead
(CIs overlap). **Ordering caveat found:** MBFL baselines sort `(file,
suspiciousness)` while ML-PMT ranks globally → multi-file ranks differ
(Metallaxis all-bugs 0.314 file-first vs 0.274 global; expressible
unaffected 0.785). Fixed in P2.6; table shows post-fix values.

**New-18 two-stage features** (implemented in `line_aggregates`:
`var_failing_prob`, `median_failing_prob`, `p90_failing_prob`,
`mean_passing_prob`, `n_operator_types`; `EXTENDED_LINE_FEATURE_COLUMNS`):
LOO two-stage ranker, all / expressible MRR (95% CI):

| Corpus | Features | all MRR | expr MRR |
|---|---|---|---|
| BugsInPy | old 13 | 0.322 [0.205,0.455] | 0.615 [0.372,0.850] |
| BugsInPy | **new 18** | 0.338 [0.224,0.469] | 0.639 [0.406,0.867] |
| QuixBugs | old 13 | 0.467 [0.318,0.626] | 0.555 [0.365,0.765] |
| QuixBugs | **new 18** | 0.460 [0.307,0.609] | 0.612 [0.413,0.821] |

Small, non-robust: BugsInPy +0.016 all / +0.024 expr; QuixBugs −0.007 all /
+0.057 expr; CIs overlap → keep default 13-feature `TwoStageRanker` (extended
features available for later).

### P2.6 — Rank-order consistency fix — *done*

All ranking producers now use one canonical order (`ml_pmt.localization.sort_ranking`:
suspiciousness desc → line_number asc → file asc): `rank_suspicious_lines`,
`TwoStageRanker`, `evaluate_baselines` (metallaxis/muse/sbfl/hybrid; hybrid also
keeps its `file` column now), `evaluate_localization`, `evaluate_quixbugs`, and
the experiment scripts (`aggregation`, `calibration_eval`, `repair_model`,
`fusion`, `two_stage_features`). Previously MBFL/MUSE/ML-PMT sorted file-first
and Hybrid dropped `file` (line-only matching).

**Corrected BugsInPy numbers (all 39 / expressible 10):**

| Method | all MRR | top1 | expr MRR |
|---|---|---|---|
| SBFL-tarantula | 0.454 | 0.33 | 0.600 |
| SBFL-ochiai | 0.452 | 0.36 | 0.617 |
| Hybrid | 0.407 | 0.28 | 0.569 |
| ML-PMT (predicted) | 0.305 | 0.23 | 0.535 |
| MBFL-real (Metallaxis) | 0.274 | 0.21 | 0.785 |
| MBFL-real (MUSE) | 0.254 | 0.18 | 0.705 |

Expressible subset unchanged for MBFL/ML-PMT; SBFL/Hybrid unchanged. QuixBugs
unchanged (single-file). Part-1 archive's MBFL-real 0.314 was the file-first
ordering (superseded). Two-stage (0.339) / full-univ two-stage (0.303) not
re-run (nested LOO ≈ 25 min; tie-break only). P2.3/P2.5 tables were computed
before this fix (relative conclusions unchanged); P2.5 baseline rows updated.

### P2.7 — Static propagation/observability features (Block 4A) — *negative*

Block-4 C1 attempt: static AST propagation features from `features/flow.py`
(16 columns: condition/loop/branch context, return/raise/assert, name flows to
return/assert/condition, used later, call, control depth, module level, scope
shape). Joined onto existing pairs by `(source_version, file, line)` — **no
mutant re-execution** — and tested via `OutcomeChangeModel(extra_numeric_features=...)`
(pair model) and the stage-2 line ranker. Command:
`uv run python scripts/experiment_propagation_features.py` (logs:
`artifacts/logs/block4_propagation.log`,
`artifacts/logs/block4_propagation_twostage.log`).

**Pair model (ML-PMT), LOO, all / expressible MRR (95% CI):**

| Corpus | Features | all MRR | expr MRR | top1 / top5 / top10 (all) |
|---|---|---|---|---|
| BugsInPy (39; 10 expr) | default (7) | 0.305 [0.184,0.437] | 0.535 [0.272,0.768] | 0.23 / 0.33 / 0.49 |
| BugsInPy | **+flow (23)** | 0.302 [0.187,0.429] | 0.521 [0.254,0.768] | 0.21 / 0.36 / 0.49 |
| QuixBugs (20; 13 expr) | default (7) | 0.474 [0.320,0.632] | 0.550 [0.351,0.753] | 0.30 / 0.75 / 0.90 |
| QuixBugs | **+flow (23)** | 0.473 [0.337,0.614] | 0.592 [0.415,0.782] | 0.25 / 0.85 / 0.90 |

Expressible paired delta (aug − default): BugsInPy **−0.015** [−0.161,+0.138];
QuixBugs **+0.043** [−0.126,+0.222] — CIs include 0.

**Stage-2 line ranker (old 13 vs +16 flow line features), LOO:**

| Corpus | Features | all MRR | expr MRR |
|---|---|---|---|
| BugsInPy | two-stage 13 | 0.322 | 0.615 |
| BugsInPy | **+flow 29** | 0.314 | 0.568 |
| QuixBugs | two-stage 13 | 0.467 | 0.555 |
| QuixBugs | **+flow 29** | 0.434 | 0.569 |

**Verdict:** static propagation/observability proxies give **no robust lift**
(BugsInPy flat/slightly worse; QuixBugs expressible + but all-bugs flat and
CIs overlap). Not adopted: default model stays the 7-column schema;
`features/flow.py` and `extra_numeric_features` remain available for a dynamic
(execution-based) propagation proxy later. Block 4 static attempt = negative
result; proceed with current model to the Java/Defects4J port unless a dynamic
proxy is prioritized.

### P2.8 — Java/Defects4J adapter + spike (Block 4B) — *done*

Landed the port-boundary adapter layer and a working Java/Defects4J data path
(see [`JAVA_SPIKE.md`](JAVA_SPIKE.md)):

- `adapters/base.py` + `adapters/builder.py`: generic checkpointed/parallel
  corpus builder driven by a language adapter; `adapters/python_bugsinpy.py`
  wraps the Python pipeline (behaviour unchanged).
- `adapters/java_defects4j.py`: Defects4J checkout/compile, buggy-vs-fixed
  test selection (prefer same test class for passing tests), diff-based buggy
  fault lines, Major mutant generation + `killMap`/`covMap` matrix (including
  failing tests via `exportKillMap`/`excludeFailingTests=false`), and JaCoCo
  per-test line coverage.
- **Patch-direction correction:** Defects4J `src.patch` is fixed→buggy, so the
  Block-3 estimator's `+`/`-` lines were inverted. Corrected estimate (854
  bugs): shape structural 321 (38%) · local_edit 285 (33%) · pure_add 248
  (29%); 606/854 (71%) have a changed buggy line, 591 (69%) mutable; line
  categories call 532 · operator 326 · literal 294 · guard 266 · assignment
  257. Docs/spec updated.
- Spike (`uv run python scripts/mlpmt.py java-spike --bugs Lang-1,Lang-27
  --pass-cap 3 --max-mutants 2000 --out artifacts/java_spike`, log
  `artifacts/logs/java_spike.log`): **9,976 rows**, 4 source versions, 13
  fault lines; Lang-27 captures 4 fail→pass flips on its failing test
  (`testCreateNumber`), plus pass→fail flips; Lang-1/Lang-14 are
  non-expressible local/omission fixes.
- Step-1 hardening: repo bootstrap works for Lang/Csv/Codec/Compress/Gson
  checkout+compile; JavaParser AST metadata (real `ast_depth`/`parent_node_type`),
  per-test coverage sidecar (`coverage.csv`), baseline/matrix stability guard,
  and parameterized/class-only JUnit test-runner fallback added. Csv-1
  re-validated (540 rows, 1,030 coverage rows, AST features populated).

### P2.9 — Java 10-bug evaluation path (Step 2) — *done (v2 fairness fixes)*

Ran a 10-bug subset across 5 first-wave projects (`Lang-16, Lang-21, Csv-1,
Csv-11, Codec-3, Codec-7, Compress-19, Compress-32, Gson-13, Gson-15`) with
the Java adapter. Added `scripts/evaluate_java.py` / `mlpmt.py evaluate-java`
for SBFL from the coverage sidecar, MBFL-real (Metallaxis/MUSE), ML-PMT
(predicted), and SBFL+prediction Hybrid, reporting strict / nearby (±5 lines) /
any-line expressibility and both mutant-line and full covered-line-universe
rankings.

**Fairness fixes after the first 20% (2/10) run:**
- line-floor sampling gives every candidate line at least one mutant even
  when candidate lines exceed the budget;
- broadened Major operators (`LIT(STRING)`, `DEL(RETURN/CONT/BREAK)`, `EVR`;
  `MLPMT_JAVA_BROAD_MUTATION=1` default);
- evaluation build used `--max-mutants 100000` (cap removed) so expressibility
  is measured over all generated mutants;
- full-universe floor ranking (SBFL Ochiai floor) added alongside mutant-line
  ranking.

Final build (`--pass-cap 6 --max-mutants 100000 --workers 3`), ~12 min:
`artifacts/java_step2_v2/` — **115,469 pair rows**, 20 source versions,
10 fault groups, all 10 fault lines sampled (`artifacts/java_step2_v2/coverage.csv`).
Logs: `artifacts/logs/java_step2_v2_build.log`,
`artifacts/logs/java_step2_v2_eval.log`.

**Expressibility (10 bugs):** strict **3/10 (30%)** = Codec-7, Compress-19,
Gson-13; nearby (±5 lines, adds Csv-11) **4/10 (40%)**; any-line fail→pass flip
**4/10 (40%)**. This matches the corrected patch-shape estimate (33%) and
literature strict anchors (~31%); the earlier 20% was a sampling-cap artifact.

**Metrics (mutant-line ranking, buggy versions; bootstrap 95% CIs on MRR):**

| Method | Overall MRR (95% CI) | top1/5/10 | Expressible MRR (3) |
|---|---|---|---|
| MBFL-real (Metallaxis) | 0.285 [0.064,0.531] | 0.20/0.40/0.40 | 0.833 |
| MBFL-real (MUSE) | 0.285 [0.065,0.532] | 0.20/0.40/0.40 | 0.833 |
| SBFL-ochiai | 0.179 [0.058,0.377] | 0.10/0.30/0.30 | 0.381 |
| Hybrid (SBFL+pred) | 0.179 [0.058,0.377] | 0.10/0.30/0.30 | 0.381 |
| ML-PMT (predicted) | 0.098 [0.050,0.162] | 0.00/0.10/0.40 | 0.162 |
| SBFL-tarantula | 0.088 [0.053,0.128] | 0.00/0.20/0.20 | 0.078 |

**Full covered-line universe (SBFL floor, max-normalized fusion):**
overall MBFL 0.177/0.176, ML-PMT 0.131, SBFL-ochiai/Hybrid 0.179,
Tarantula 0.088; expressible MBFL 0.379, ML-PMT 0.214, SBFL-ochiai/Hybrid
0.381. The max-normalized floor ties top mutation and top SBFL scores, which
dilutes MBFL's expressible lead; mutant-line ranking is the more informative
readout. CIs remain very wide at n=10 / 3 expressible — treat as a smoke test,
not a conclusion.

---

## Status board

| ID | Experiment | Status | Result |
|---|---|---|---|
| P2.0 | Expressibility-aligned baseline (A1) | done | MBFL-real wins; ML-PMT two-stage > SBFL |
| P2.1 | Defects4J de-risk (Block 3) | **A0 done** | corrected P2.8: 33% local-edit / 69% mutable token / 29% pure omissions / lit. 31–81% expressible; port justified, spike next |
| P2.2 | Omission-fault mining (Block 2) | **done** | 33/62 omission-like; 5/20 in-corpus expressible; 2 pure omissions |
| P2.3 | Architecture experiments (Block 1) | **done** | no robust cheap lift; soft-OR best; C1 needed |
| P2.4 | Corpus expansion 39→49 | tried/reverted | +1 expressible; ML-PMT expr 0.447 |
| P2.5 | Config lock-in: MUSE baseline + new-18 features | **done** | MUSE added (BugsInPy 0.254/0.705, QuixBugs 0.599/0.769 expr); new-18 small/NS; ordering inconsistency found |
| P2.6 | Rank-order consistency fix | **done** | canonical global sort; MBFL-real 0.274 (was 0.314), ML-PMT 0.305; expressible unchanged |
| P2.7 | Static propagation features (Block 4A) | **done (negative)** | +flow pair model: BugsInPy 0.302/0.521 vs 0.305/0.535; QuixBugs 0.473/0.592 vs 0.474/0.550; paired CIs include 0; stage-2 also flat/worse; not adopted |
| P2.8 | Java/Defects4J adapter + spike (Block 4B) | **done** | generic adapter boundary + working Java pair matrix (Lang-1/Lang-27, 9,976 rows); Defects4J patch-direction correction (33% local-edit / 69% mutable / 29% pure omission) |
| P2.9 | Java 10-bug evaluation path (Step 2) | **done** | v2: 10 bugs / 5 projects, 115,469 rows, all fault lines sampled; strict expressible 3/10 (nearby/any 4/10); overall mutant-line MBFL/MUSE 0.285, ML-PMT 0.098, SBFL-ochiai 0.179 (CIs overlap); v2 fixes line floor, broad ops, uncapped eval, full-universe reporting |
