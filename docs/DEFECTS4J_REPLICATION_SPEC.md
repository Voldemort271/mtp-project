# Defects4J / Metallaxis / MUSE — replication spec and expressibility estimate

Part-2, Block 3 (Track A0) de-risk. Goal: decide whether to port the pipeline
to Java/Defects4J before spending months on the port.

---

## 1. What the reference protocols do

### MUSE — Moon, Kim, Kim, Yoo, "Ask the Mutants" (ICST 2014)
- **Subjects:** 5 real C programs from SIR: `flex` 2.4.7, `grep` 2.2, `gzip`
  1.1.2, `sed` 1.18, `space`; **14 faulty versions** (3/program, grep 2).
- **Mutation:** Proteum (Agrawal C operators); mutants generated only on
  statements covered by at least one failing test; one mutant per mutation
  point/operator (e.g. avg 14,557 used + 6,135 dormant mutants/version).
- **Score:** per mutant `M(m)` = (failing→passing − passing→failing scaled) by
  the count when inserted; statement score = **mean** over its mutants.
- **Metrics:** statements examined, EXAM, Locality Information Loss (LIL).
- **Headline:** localises after reviewing 7.43 statements on average (~25×
  better than the best SBFL, Op2), 11/14 best.

### Metallaxis — Papadakis & Le Traon, "Metallaxis-FL" (STVR 2015)
- **Subjects:** benchmark set 1 = Siemens suite (7 C programs, 132 faults; 131
  with a failing test); set 2 = larger SIR programs (`gzip` 7, `grep` 8, `flex`
  13, `space` 34 detectable faults; **40 used**).
- **Mutation:** Proteum; statement-based vs mutation-based; also synthetic
  **mutant-faults** (100/program).
- **Score:** per-mutant suspiciousness (Ochiai-like over changed test
  outcomes), statement score = **max** over its mutants.
- **Metrics:** cumulative % faults localised vs % statements inspected
  ("score"); headline average score 95% (mutation) vs 77–79% (statement).

### Defects4J — Just et al. (ISSTA 2014; v2.0.0, 2020)
- **854 active bugs**, 17 projects (`Chart, Cli, Closure, Codec, Collections,
  Compress, Csv, Gson, JacksonCore, JacksonDatabind, JacksonXml, Jsoup, JxPath,
  Lang, Math, Mockito, Time`); 864 patches incl. 10 deprecated.
- Per bug: `patches/<bug>.src.patch` (fix) and `.test.patch`, modified classes,
  buggy/fixed checkouts, developer JUnit tests (triggering tests), build via
  Maven/Gradle; **JDK 8/11**; Java mutation tools **Major / PIT (Pitest)**;
  coverage via JaCoCo.
- **Known caveats (literature):**
  - ~10% of real faults involve a non-mutatable statement (Pearson et al. 2016/17).
  - Coupling with mutants: **80.7%** of 337 faults coupled to ≥1 Major/PIT
    mutant (Laurent et al., ICSTW 2022); **51.0%** strongly coupled (144
    faults, 2023); **30.9%** satisfy both MBFL assertions on Defects4J
    (Xing et al., 2025); almost no real fault is *reversible* by a single
    mutant (weaker "fix-mimicry" notion than our expressibility).

---

## 2. Our protocol for the head-to-head

| Item | Choice |
|---|---|
| Subjects | Defects4J v2.0.0; start with a 50-bug stratified sample, scale to all 854 if cheap |
| Fault lines | code lines removed/changed by `src.patch` (map to buggy lines); **pure_add/omission bugs recorded separately with gap ground truth** |
| Expressibility | `scripts._common.is_expressible`: a first-order fault-line mutant flips a failing test; report **overall + expressible subset + bootstrap 95% CIs** (never tune the filter on the fault) |
| Operators | map our 23 families to Java (MOR, ROOR, COR, BOR, ASR, LCR, UOI, RTR, NOTR, CBR, CDR, OSW/VPM/ASW equivalents, SCP→string literals); bytecode mutation via **PIT/Major** to avoid per-mutant `javac` |
| Execution | JUnit per mutant; bug-related tests = fail buggy ∧ pass fixed; cap passing sample; per-test coverage via JaCoCo |
| Baselines | SBFL-ochiai/tarantula; MBFL-real (Metallaxis + MUSE formulas); ML-PMT (pair model + line score, two-stage); Hybrid |
| Metrics | Top-1/5/10, MRR, EXAM; per-project breakdown; bootstrap 95% CIs; **cost** (mutant executions, wall-clock) |
| ML-PMT split | leave-one-bug-out (hold out the bug's buggy + fixed versions) |
| Reproducibility | stable seeds, per-bug checkpoints, flaky-cell guard, log files; report build-sensitivity ranges |

**Decision gate:** run a 1–2 bug Java/Defects4J spike (checkout, compile,
mutants, JUnit, coverage). If a 50-bug sample confirms ~50%+ expressibility,
commit to the Java port (A2); otherwise reconsider.

---

## 3. Our patch-shape estimate (this repo, no execution)

Command: `uv run python scripts/mlpmt.py d4j-estimate` (reads the local
Defects4J framework at `benchmarks/work/_defects4j_framework`; output
`artifacts/defects4j_expressibility.csv`, 854 rows).

> **Patch-direction correction (P2.8):** Defects4J's `src.patch` is the *reverse*
> diff (fixed → buggy), because checkout derives the buggy revision by applying
> it to the fixed revision. The estimator originally parsed it as buggy → fixed,
> swapping pure additions/net removals and reporting fixed-side lines. It now
> normalizes `+` lines as buggy-side changed lines and `-` lines as fixed-side
> lines. Numbers below are post-fix (same code on `main` and `java-defects4j`).

| Metric | Result |
|---|---|
| Active bugs / projects | 854 / 17 (10 deprecated skipped) |
| Fix shape | structural 321 (38%) · **local_edit 285 (33%)** · pure_add 248 (29%) |
| Classification | pure_add 248 · net_insertion 327 · balanced 201 · net_removal 78 |
| Bugs with a changed/removed buggy code line | **606/854 (71%)** |
| Mutable token on such a line | **591/854 (69%)** |
| Changed-line categories | call 532 · operator 326 · literal 294 · guard 266 · assignment 257 · return 184 · method/class 105 · new 87 · unary 78 · control 76 |

Per-project **local_edit** rate ranges from `Time` 15% / `Gson` 22% /
`JacksonCore` 23% / `JacksonDatabind` 24% to `Math` 42% / `Csv` 44% /
`Chart` 46% / `Codec` 50%.

**Interpretation (estimated first-order expressible fraction, Java):**
- conservative patch-shape heuristic: **~33%** (small in-place edits),
- wider mutable-line heuristic: **~69%** (a mutable token on a changed line),
- literature coupling: **51%** (strong) to **80.7%** (broad),
- strict both-assertions: **31%**,
- pure omissions (no removed buggy code line): **29%** (`pure_add`) — a large
  share, matching our Block-2 omission finding and the spike's non-expressible
  Lang-1/Lang-14 cases.

So the Java/Defects4J benchmark is plausibly **~33–80% expressible** — still
well above our BugsInPy-Python slice's **26%** — and supports the Java port,
subject to the 1–2 bug spike. (Caveat: shape heuristics do not measure
observability; treat as an estimate, not a measurement.)

## 4. Reproduce
```bash
git clone --depth 1 https://github.com/rjust/defects4j.git \
  benchmarks/work/_defects4j_framework
uv run python scripts/mlpmt.py d4j-estimate
```
