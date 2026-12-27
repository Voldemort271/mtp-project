# Next 2 weeks — laptop work plan (Part 2, Blocks 1–4)

Working document. Context: only the laptop (Ryzen 7 5800H, 16 GB RAM, RTX 3050
4 GB) for two weeks; the 64 GB university machine is ~1 month away; cloud is an
optional bridge. **No Java port exists yet**, so the Defects4J corpus build is
deferred. All Python work here fits the laptop (16 GB is enough); the GPU is not
needed.

---

## Block 1 (Days 1–3) — Architecture experiments (Track C) — **DONE**

> Results in [`RESULTS_HISTORY.md`](RESULTS_HISTORY.md) (P2.3): no robust cheap
> lift; soft-OR aggregation is the only consistent (small) positive. Keep focus
> on Blocks 2–4 (omission mining, Defects4J de-risk, C1 propagation features).

Run the existing experiment scripts on both corpora (BugsInPy 39 bugs / 236k
rows; QuixBugs 20 bugs / 52k rows); report **overall + expressible subset** with
**bootstrap CIs**.

Scripts:
- `scripts/experiment_aggregation.py` — line aggregation: max / mean / median / soft-OR / top-2 / top-3
- `scripts/experiment_calibration.py`, `experiment_calibration_eval.py` — Platt / isotonic calibration
- `scripts/experiment_fusion.py` — learned SBFL+mutation fusion (C3)
- `scripts/experiment_two_stage_features.py` — old 13 vs new 18 line features
- `scripts/experiment_repair_model.py` — repair/fail-only training variants (A/B/C)
- `scripts/compare_models.py` — model-configuration comparison

**Goal:** find whether any C3/C4/two-stage variant gives a real lift over the
current ML-PMT (BugsInPy 0.306 all / 0.535 expr; QuixBugs 0.443 all / 0.550
expr).

**Deliverable:** results table (MRR ± CI) → `docs/RESULTS_HISTORY.md`.
**Success:** a variant beats current ML-PMT with a CI excluding 0.

---

## Block 2 (Days 4–5) — Omission-fault mining (Track B0) — **DONE**

> Results in [`RESULTS_HISTORY.md`](RESULTS_HISTORY.md) (P2.2): **33/62**
> BugsInPy fixes are omission-like (guard 19 · function 8 · control 3 · return
> 2 · call 1); 20 are in the 39-bug corpus and only **5 are expressible**;
> pure omissions `tqdm-3`, `black-19`. QuixBugs: 3/20 omission-like (1
> expressible). Output `artifacts/omission_faults.csv`
> (`mlpmt.py omission`).

- Classify BugsInPy/QuixBugs patches: commission vs **omission**; pure-add vs
  net-insertion; type of added code (guard / condition / statement / return / call).
- Build a labeled omission subset and define insertion-point/gap ground truth.

Starting facts (already measured): 0 pure-add, 21/40 net-insertion, 16
single-fault-line bugs; `tqdm-3` is a pure omission (failing test but no removed
code line → no fault line → dropped).

**Deliverable:** `scripts/mine_omission_faults.py` + `omission_faults.csv` + counts.

---

## Block 3 (Days 6–7) — Defects4J de-risk (Track A0) — **DONE**

> Results in [`RESULTS_HISTORY.md`](RESULTS_HISTORY.md) (P2.1) and
> [`DEFECTS4J_REPLICATION_SPEC.md`](DEFECTS4J_REPLICATION_SPEC.md): 854 active
> Defects4J bugs — after patch-direction correction: 33% local-edit
> (conservative), 69% mutable changed-line token, 29% pure omissions;
> literature coupling 51–81%, both MBFL assertions 31%. Port likely worth it
> (~33–80% vs 26% BugsInPy); gate on a 1–2 bug Java spike.

- Write a one-page **replication spec** from the Metallaxis / MUSE / Defects4J
  protocols (subjects, faults, tests, operators, metrics).
- **Defects4J expressibility estimate:** sample ~20–50 bugs' patches and judge
  whether a first-order mutant on the fault line could express each.
  This decides whether the Java port is worth it before months of work.

**Deliverable:** replication spec + estimated expressible fraction.

---

## Block 4 (Days 8–10) — C1 propagation proxy: static attempt **DONE (negative)**

> Results in [`RESULTS_HISTORY.md`](RESULTS_HISTORY.md) (P2.7). Static AST
> propagation features (`features/flow.py`, 16 columns, joined without mutant
> re-execution) gave no robust lift: pair model BugsInPy 0.305→0.302 all /
> 0.535→0.521 expr, QuixBugs 0.474→0.473 all / 0.550→0.592 expr (paired CI
> includes 0); stage-2 +flow also flat/worse. Not adopted — default stays the
> 7-column schema. Logs: `artifacts/logs/block4_propagation.log`,
> `artifacts/logs/block4_propagation_twostage.log`. Dynamic/execution-based
> propagation proxy deferred; next step is the Java port scaffold.

- **Option A (tried, static): C1 propagation/observability proxy.**
- **Option B (next): Java port scaffold.** JDK + JavaParser, operator
  interface, one operator, run on a toy Java project (no Defects4J full build).

**Deliverable:** prototype + lift number (A — static negative, recorded), or
validated scaffold (B).

---

## What NOT to do on the laptop
- The Defects4J corpus build (needs the Java port; 1–3 days even after).
- More corpus expansion (tried: +1 expressible; not the lever).
- More operator tweaks (tried: negative; dead end).

## End-of-2-weeks deliverables
1. Architecture experiment table with bootstrap CIs (Block 1).
2. Omission-fault labeled subset + counts (Block 2).
3. Metallaxis/MUSE/Defects4J replication spec + expressibility estimate (Block 3).
4. C1 propagation prototype + lift, or Java port scaffold (Block 4).

## Compute notes
- Blocks 1–3 and Block-4A all fit the laptop.
- Cloud (spot VM) only matters once the Java port is ready (a 50-bug Defects4J
  corpus ≈ tens of dollars; see the Defects4J compute estimate).
