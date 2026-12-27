# Changelog — Part 2 roadmap

All planned changes for Part 2, grouped by track. Status: `done` · `in progress`
· `planned` · `blocked`. Effort is a rough estimate for one person.

Part-1 context: [`part1/CHANGELOG_HISTORY.md`](part1/CHANGELOG_HISTORY.md). Experiment
log: [`RESULTS_HISTORY.md`](RESULTS_HISTORY.md).

---

## Track A — Benchmark alignment (Metallaxis / MUSE / Defects4J)

Goal: compare SBFL vs mutation-based FL vs ML-PMT on the **same faults and
metric**, on benchmarks where first-order mutants can express the faults, plus
execution cost.

| ID | Change | Priority | Effort | Status |
|---|---|---|---|---|
| A0 | Retrieve Metallaxis/MUSE/Defects4J subjects, fault sets, tests, operators, metrics; write a replication spec | High | 1–2 w | planned |
| A1 | Expressibility-aligned evaluation on current corpora | High | 2–4 w | **done** (see P2.0) |
| A2 | Java pipeline for MUSE subjects / Defects4J (mutation engine, JUnit+JaCoCo, features, corpus) | High | 4–6 mo | planned |
| A3 | C pipeline for Metallaxis subjects (libclang, gcov) | Medium | 3–5 mo | planned |
| A4 | Head-to-head: SBFL / Metallaxis / MUSE / ML-PMT + cost table | High | 2–4 w | planned |

## Track B — Omission faults

Goal: localize faults where code is **missing** (no line to blame) — mine them,
rank insertion points, add insertion operators, learn a missing-statement
predictor.

| ID | Change | Priority | Effort | Status |
|---|---|---|---|---|
| B0 | Define & mine omission faults (pure-add vs modify patches); labeled subset from BugsInPy/Defects4J | High | 2–3 w | planned |
| B1 | Gap/insertion-point representation (rank gaps alongside lines) | High | 2–4 w | planned |
| B2 | Insertion mutation operators (guard / statement / return / condition) | Medium | 4–6 w | planned |
| B3 | Omission predictor (would inserting code at gap *g* flip a failing test?) | High | 6–10 w | planned |
| B4 | Insertion-point evaluation + unified line/gap ranking | Medium | 2–4 w | planned |

Note: Part 1 already surfaced a concrete omission case — `tqdm-3` has a failing
test but **no removed code line**, so it has no fault line and was dropped.

## Track C — Architecture improvements

Goal: close the **prediction-error** gap (ML-PMT 0.45–0.55 vs MBFL-real 0.79 on
expressible faults). Only refactors that add signal or align the objective are
expected to help.

| ID | Change | Priority | Effort | Status |
|---|---|---|---|---|
| C1 | Propagation/observability features (does the mutated value reach an assertion?) — reachability→infection→propagation | High | 4–8 w | static proxy tried, no lift (P2.7); dynamic planned |
| C2 | Line-level learning-to-rank (replace per-pair classification + formula) | Medium | 3–5 w | planned |
| C3 | Learned SBFL fusion (feed SBFL/coverage as features, not raw `max`) | Medium | 1–2 w | planned |
| C4 | Aggregation/calibration (mean→max/top-k, isotonic, per-project normalization, file-size prior) | Low–Med | 1–2 w | planned |

## Track D — Corpus strategy

Goal: a larger, expressibility-aligned corpus without per-project porting pain.

| ID | Change | Priority | Effort | Status |
|---|---|---|---|---|
| D1 | Re-apply 49-bug expansion (tqdm 3,7; thefuck 9,10,12,19–24) — checkpoints retained | Low | ~1 h | reverted, pending |
| D2 | Add a modern (3.11-friendly) project to the Python corpus if one provisions cleanly (e.g. PySnooper) | Low | 1–3 d | planned |
| D3 | Use the Java/Defects4J corpus as the primary aligned benchmark (subsumes A2) | High | (A2) | planned |

---

## Suggested sequencing

1. **Now:** A1 (done) → document the expressibility-aligned story.
2. **Weeks 1–4:** A0 replication spec; B0 omission mining; C3+C4 (cheap score
   experiments, validated with bootstrap CIs on expressible subsets).
3. **Months 2–4:** A2 Java/Defects4J end-to-end; B1+B2 gap representation and
   insertion operators.
4. **Months 4–6:** B3 omission predictor; A4 head-to-head; C1 propagation
   features.
5. **If required:** A3 C/Metallaxis port.

## Quick wins to have results in hand

- **C3 + C4** (learned SBFL fusion + aggregation/calibration): ~1–2 weeks, no
  rebuild, validated on the expressible subsets.
- **B0** omission classification: ~2–3 weeks, gives concrete omission-fault
  counts and a labeled subset.
