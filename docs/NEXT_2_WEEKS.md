# Next 2 weeks — laptop work plan (Part 2, Blocks 1–4)

Working document. Context: laptop (Ryzen 7 5800H, 16 GB RAM, RTX 3050 4 GB);
the 64 GB university machine is ~1 month away; cloud is an optional bridge.
**Status update (P2.10):** the full Python pipeline has been reproduced on
`main` (rebuilt 237,158-row corpus, SBFL sandbox fix, UOI fix, 37 tests); the
Java/Defects4J adapter, Lang-1/Lang-27 spike, and 10-bug evaluation are landed
on `java-defects4j` (P2.8–P2.9). The Python work and the 10-bug Java path fit
the laptop; a 50-bug Java build may need cloud/university compute.

---

## Block 1 (Days 1–3) — Architecture experiments (Track C) — **DONE**

> Results in [`RESULTS_HISTORY.md`](RESULTS_HISTORY.md) (P2.3): no robust cheap
> lift; soft-OR aggregation is the only consistent (small) positive. Keep focus
> on Blocks 2–4 (omission mining, Defects4J de-risk, C1 propagation features).

Run the existing experiment scripts on both corpora (BugsInPy 39 bugs / 237k
rows; QuixBugs 20 bugs / 52k rows); report **overall + expressible subset** with
**bootstrap CIs**. P2.10 rerun: BugsInPy mean 0.315 all / 0.450 expr; QuixBugs
mean 0.465 all / 0.500 expr.

Scripts:
- `scripts/experiment_aggregation.py` — line aggregation: max / mean / median / soft-OR / top-2 / top-3
- `scripts/experiment_calibration.py`, `experiment_calibration_eval.py` — Platt / isotonic calibration
- `scripts/experiment_fusion.py` — learned SBFL+mutation fusion (C3)
- `scripts/experiment_two_stage_features.py` — old 13 vs new 18 line features
- `scripts/experiment_repair_model.py` — repair/fail-only training variants (A/B/C)
- `scripts/compare_models.py` — model-configuration comparison

**Goal:** find whether any C3/C4/two-stage variant gives a real lift over the
current ML-PMT (P2.10 BugInPy 0.315 all / 0.450 expr; QuixBugs 0.406 all / 0.500
expr; historical v6 baseline 0.305/0.535 and 0.443/0.550).

**Deliverable:** results table (MRR ± CI) → `docs/RESULTS_HISTORY.md`.
**Success:** a variant beats current ML-PMT with a CI excluding 0.

---

## Block 2 (Days 4–5) — Omission-fault mining (Track B0) — **DONE**

> Results in [`RESULTS_HISTORY.md`](RESULTS_HISTORY.md) (P2.2; reproduced with
> all checkouts in P2.10): **35/64** BugsInPy fixes are omission-like (guard 20
> · function 9 · control 3 · return 2 · call 1); 20 are in the 39-bug corpus
> and **4 are expressible**; pure omissions `tqdm-3`, `thefuck-18`, `black-19`.
> QuixBugs: 3/20 omission-like (1 expressible). Output 84 rows in
> `artifacts/omission_faults.csv` (`mlpmt.py omission`).

- Classify BugsInPy/QuixBugs patches: commission vs **omission**; pure-add vs
  net-insertion; type of added code (guard / condition / statement / return / call).
- Build a labeled omission subset and define insertion-point/gap ground truth.

Starting facts (already measured): 0 pure-add, 21/40 net-insertion, 16
single-fault-line bugs; `tqdm-3` is a pure omission (failing test but no removed
code line → no fault line → dropped).

**Deliverable:** `scripts/mine_omission_faults.py` + `omission_faults.csv` + counts.

---

## Block 3 (Days 6–7) — Defects4J de-risk (Track A0) — **DONE**

> Results in [`RESULTS_HISTORY.md`](RESULTS_HISTORY.md) (P2.1; corrected P2.8)
> and [`DEFECTS4J_REPLICATION_SPEC.md`](DEFECTS4J_REPLICATION_SPEC.md): 854
> active Defects4J bugs — **33% local-edit** (conservative), **69% mutable
> changed-line token**, **29% pure omissions**; literature coupling 51–81%,
> both MBFL assertions 31%. Port likely worth it (~33–80% vs 26% BugsInPy);
> 1–2 bug Java spike done (P2.8), 10-bug eval done (P2.9).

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
> `artifacts/logs/block4_propagation_twostage.log`.
> **Option B (Java scaffold) is done on `java-defects4j`:** generic adapter
> boundary + Defects4J adapter + Lang-1/Lang-27 spike (9,976 rows) and 10-bug
> v2 evaluation (115,469 rows, strict 3/10 expressible), P2.8–P2.9. Next:
> reproduce from a fresh toolchain, then scale to a 50-bug stratified subset.

- **Option A (tried, static): C1 propagation/observability proxy.**
- **Option B (done, Java): Java port scaffold + 10-bug path on
  `java-defects4j`; scale to 50 bugs next.**

---

## What NOT to do on the laptop
- A full 50+/854-bug Defects4J corpus build (needs cloud/university compute;
  the 10-bug v2 build fits the laptop in ~12 min once the toolchain is ready).
- More Python corpus expansion (tried: +1 expressible; not the lever).
- More operator tweaks (tried: negative; dead end).

## End-of-2-weeks deliverables
1. Architecture experiment table with bootstrap CIs (Block 1) — **done** (P2.3,
   reproduced P2.10).
2. Omission-fault labeled subset + counts (Block 2) — **done** (P2.2/P2.10:
   84 rows, 35/64 BugsInPy omission-like).
3. Metallaxis/MUSE/Defects4J replication spec + expressibility estimate (Block
   3) — **done** (P2.1/P2.8: 33% local-edit, 29% pure omission).
4. C1 propagation prototype + lift, or Java port scaffold (Block 4) — **done**:
   static C1 negative (P2.7); Java scaffold + 10-bug eval on `java-defects4j`
   (P2.8–P2.9). Next: fresh-toolchain reproduction + 50-bug scale.

## Compute notes
- Blocks 1–3 and Block-4A all fit the laptop.
- Cloud (spot VM) only matters once the Java port is ready (a 50-bug Defects4J
  corpus ≈ tens of dollars; see the Defects4J compute estimate).
