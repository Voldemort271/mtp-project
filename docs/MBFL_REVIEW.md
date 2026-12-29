# Mutation-Based Fault Localization — model review & component comparison

Block-4 preparation. Reviews the mutation-based FL (MBFL) family plus closely
related predictive/reduction work, then compares the components we share
(mutant generator, mutant budget/sampling, operator set, fault-line ground
truth, tests/coverage, scoring, metrics, cost) with **our ML-PMT / MBFL-real**
implementation.

---

## 1. Model landscape

### Classic MBFL (statement-level, execute mutants)

| Model | Paper | Core idea | Mutation / tool | Subjects |
|---|---|---|---|---|
| **Metallaxis-FL** | Papadakis & Le Traon, STVR 2015 | per-mutant Ochiai on **killed** mutants (failing vs passing tests); statement = **max** over its mutants | Proteum (C, source) | Siemens 131 fixtures + larger SIR (40 faults) |
| **MUSE** | Moon, Kim, Kim, Yoo, ICST 2014 | **stricter kill**: failing→passing and passing→failing only; statement = **mean** over mutants; LIL metric | Proteum (C) | 5 SIR programs, 14 faulty versions |
| Selective MBFL | Papadakis & Le Traon, ISSTA 2014 | operator selection: 22–45 % of mutants (Selective1–4) ≈ all mutants; 10 % random sampling ≈ 0.89 score | Proteum | Siemens / SIR |
| MBFL reduction | SOME (QRS 2017), HMER (2020) | statement-oriented sampling / dynamic execution reduction: 74–93 % cost cut, similar accuracy | C | 112–130 faulty versions |
| Predicate switching (FLIP) | Xu, Zou, Xue, ICSME 2020 | mutated-predicate inference + SBFL (not pure MBFL) | Java, Defects4J 1.5 (438 faults) | Defects4J |
| MBFL formulae family / **BLMu** | Wang et al., STVR 2024 | 25 SBFL formulae transformed to MBFL + **mutant weighting** (mutants not equivalent); beats MUSE/Metallaxis (+106 % Top-1 statement) | Major/PIT? (Java) | Defects4J 395 faults |
| **SIMFL** (ahead-of-time MBFL) | KAIST, 2019/2021 | learns failure patterns from *prior* mutation analysis; inference cheap; sampling study | Java | Defects4J 203 faults (55 % top-1, 78 % top-5) |
| Predictive mutation testing | Zhang et al., ICSE 2019 | predicts whether a mutant is killed (not FL itself) | — | Java |
| **ML-PMT (ours)** | Part 1 | per-(mutant,test) classifier predicts outcome flips; line score from predicted probabilities; optional learned line ranker | **LibCST** (Python), 23 operator families | BugsInPy 39 (3 proj) + QuixBugs 20 |

### Empirical / coupling studies (definitions of "expressible")

| Study | Finding |
|---|---|
| Pearson et al., 2016/2017 | on Defects4J real faults: artificial faults don't predict FL rankings; MUSE poor on real faults; ~**10 %** of real faults involve a **non-mutatable** statement; almost no real fault is *reversible* by one mutant |
| Titcheu Chekam et al., 2016 | Metallaxis vs MUSE on real faults: ≈18 % / 37 % of statements to reach the fault; Top-10 ≈ 50 % / 80 % |
| **Laurent et al., ICSTW 2022** | Defects4J 2.0 (337 faults, Pitest + Major): **80.7 %** coupled to ≥1 mutant |
| **How Closely…, 2023** | 32,002 mutants / 31 operators / 144 faults: **51.0 %** of faults have ≥1 strongly-coupled mutant (9.9 % of mutants) |
| **Xing et al., 2025** | Defects4J: only **11.4 %** of mutants killed; **30.9 %** of faults satisfy both MBFL assertions |
| Allamanis et al., 2016 | tailored + traditional mutants coupled to more Defects4J defects at line scope (+14 pp) |
| Gopinath et al., 2016 | random mutant sampling ≥ operator selection; limit of reduction ~13 % mean |
| **Rezaalipour & Furia, EMSE 2024** | first Python FL study: 135 BugsInPy bugs (13 projects); Metallaxis > Muse (~11 % of subjects); MBFL best **on mutable bugs**; **MBFL avg 15,774 s/bug** (vs ~4,800 s/bug Java/Defects4J), 313 bugs ≈ 5 CPU-months |

**Takeaway:** MBFL is an *expressibility- and coupling-dependent* family:
definitions of "killed" (any outcome change vs fail→pass), sampling, operator
set, and fault nature (mutable vs non-mutatable) move results more than the
formula. Real-fault coupling is high (51–81 %) for Java tools, low for
first-order Python operators in our slice (26 %).

---

## 2. Component comparison

### 2.1 Mutant generator / toolchain

| Component | Metallaxis / MUSE | Defects4J studies (Major/PIT, JL) | SIMFL / BLMu | **Ours (ML-PMT / MBFL-real)** |
|---|---|---|---|---|
| Tool | Proteum (C, source-level) | Major, Pitest (Java **bytecode**); JavaParser/Spoon source; μBERT token LM | Major/PIT | **LibCST** (Python source, formatting-preserving) |
| Order | first-order | first-order (μBERT also 2nd) | first-order | first-order |
| Mutant validity | compile-valid by construction in Proteum | bytecode valid; source needs javac | bytecode | Python parses; dedup; no compile step |
| Determinism | tool seed | tool seed | seed | deterministic `_stable_seed(version, file)` per file; explicit sampling modes |
| Coverage filter | MUSE: only statements covered by ≥1 failing test | full class/method scopes | mutants | all candidate lines; optional `coverage_floor` mode |
| Fault-agnostic | yes | yes | yes | **yes** (no fault-label leak; seed independent of fault) |

### 2.2 Operator set

| | Operators |
|---|---|
| Proteum (C) | Agrawal-level mutation operators (arithmetic, relational, logical, unary, constants, etc.); selective sets (22–45 % mutants) |
| Major / PIT (Java) | traditional Java operators: AOR/LOR/COR/…, conditionals (boundary/negate), math, increments, returns, void calls, literals, etc.; `DEFAULTS` / `STRONGER` / `ALL` |
| μBERT | token replacement predicted by a pre-trained LM (1st/2nd order) |
| **Ours (Python, 23 families)** | **MOR** (`+ - * / @ % // **`) · **ROOR** (`== != < <= > >=, in, not in, is, is not`) · **COR** (`and`/`or`) · **CBR** (drop boolean operand) · **OSW** (operand swap) · **ASR** (`+= -= … &= |= ^= <<= >>=`) · **BOR** (`& \| ^ << >>`) · **LCR** (numeric/bool literal) · **NOTR** (`not`) · **AAR** (arg removal) · **INX** (index/slice) · **VPM** (variable ±1) · **UOI** (unary insert/remove) · **LVR** (literal-value) · **SCP** (string/regex) · **ASW** (attr-name swap) · **ATTR** (drop attr) · **CDR** (if True/False) · **RTR** (return replacement) · **ARC** (swap args) · **EXM** (`==`↔`in`) · **FCS** (call swap `any/all`, `min/max`) · **SVR** (shift arg) |
| Corpus note | — | — | — | Historical v6 BugsInPy corpus used a **19-operator** subset (FCS, OSW, VPM, ASW not observed); the P2.10 rebuilt corpus includes the full engine (incl. `cmp`/OSW/VPM/ASW/FCS); QuixBugs observed 21; engine exposes 23 |

**Gap:** our Python operator set has no `++/--`, `instanceof`-like, try/catch
insertion, or void-call operator; Proteum/Java sets are richer in C/Java
idioms. For Defects4J the 23 families map onto Major operators on
`java-defects4j` (AOR/LOR/SOR/COR/ROR/ORU/LVR/STD + broadened
LIT(STRING)/DEL(RETURN/CONT/BREAK)/EVR).

### 2.3 Mutant budget / sampling

| | Budget / sampling |
|---|---|
| MUSE | one mutant per mutation point per operator, only on statements covered by ≥1 failing test; avg **14,557** used + **6,135** dormant mutants/version |
| Metallaxis | full Proteum set; studies sampling 10–50 %; selective sets 22–45 %; 10 % sampling ≈ 0.89 effectiveness |
| Defects4J coupling | 32,002 mutants over 144 faults; tailored 258 defects; usually all mutants in class/method scope |
| SIMFL | uniform 10 % retains **80 %** top-1; **stratified sampling harmful** (large methods need more mutants) |
| **Ours (BugsInPy)** | per fault **file+version cap 300** (tqdm **400**); default **`stratified_floor`**: round-robin one candidate/line then deepen; alternatives `uniform`, `coverage_floor`; `MLPMT_OPERATOR_WEIGHTS` to exclude/boost operator classes |
| **Ours (QuixBugs)** | cap **200** per program (single file) |

**Gap/consideration:** our cap is per-file and *stratified* by line — the
opposite of SIMFL's empirical finding (uniform better; stratified harmful).
The v7 sampling experiments should be read against SIMFL. Our cap is also much
smaller than Proteum/PIT exhaustive sets (300 vs thousands), by design for cost.

### 2.4 Fault-line ground truth

| | Fault lines |
|---|---|
| Metallaxis/MUSE | faulty *statements* (changed/deleted, executable) |
| Defects4J FL studies | statements modified/deleted by `src.patch`; insertion-only → **next statement** (FLIP/Pearson); ~10 % non-mutatable statements placed at the end |
| **Ours** | code lines removed/changed by the fix (`fault_lines`), blank/comment-only dropped; **263 lines / 39 bugs** (median 7/bug); **pure-add (omission) fixes have no fault line and are dropped** (e.g. `tqdm-3`, `black-19`) |

**Gap:** we drop pure omissions while the literature assigns the following
statement. Block 2 produced insertion-gap ground truth (`artifacts/omission_faults.csv`);
Block 4 / B1–B3 should use gaps.

### 2.5 Tests & coverage

| | Tests | Coverage |
|---|---|---|
| MUSE/Metallaxis | test pools (coverage-adequate / block / branch / mutation adequate); exclude crashing tests | gcov / GCov |
| Defects4J | developer JUnit suite; triggering tests = fail buggy, pass fixed | JaCoCo per-test |
| **Ours** | all bug-related failing tests (fail buggy ∧ pass fixed) + **≤6 random passing tests** (`_PASSING_CAP=6`, deterministic); mean **8.7** tests/version | coverage.py per-test contexts (line coverage) |

**Gap:** passing-test sample (6) is tiny vs full developer suites → `p_killed`
and MUSE's p2f term are estimated from few passing tests. Sensitivity check
recommended (needs a rebuild or reweighting).

### 2.6 Scoring formula & aggregation

| | Per-mutant score | Line aggregation |
|---|---|---|
| **Metallaxis** | Ochiai over killed mutants: `f / sqrt(F·(f+p))` (`f`=changed failing tests, `p`=changed passing tests; "killed"=any behavior change) | **max** over mutants |
| **MUSE** | `(F^k − P^k · ΣF / ΣP) / |F|` with `F^k`=fail→pass, `P^k`=pass→fail | **mean** over mutants |
| BLMu | 25 SBFL formulae on mutants + **mutant weights** | weighted |
| **Ours MBFL-real** | `f / sqrt(F·(f+p))` with `outcome_changed` (pass/fail flip; `max` collapse per (line,test), distinct-test counts) | **max** (Metallaxis) — **MUSE not implemented** |
| **Ours ML-PMT predicted** | same formula but probabilities: collapse `(line,test)` by **mean** probability; `f = Σ predicted` failing, `p = Σ predicted` passing | mean-prob + formula (`max` for two-stage features) |
| Ours two-stage | learned line ranker over ~13–18 aggregate features | — |

**Gaps:** (a) no **MUSE baseline** in our code — cheap to add: our corpus has
`baseline_test_result` + `outcome_changed`, so `F^k` and `P^k` are recoverable;
(b) our kill definition is pass/fail flips only (no "different failure reason"),
so it is Metallaxis under a coarse oracle; (c) our predicted formula collapses
by mean probability while MBFL-real uses max.

### 2.7 Metrics, protocol, cost, scale

| | Literature | **Ours** |
|---|---|---|
| Metrics | Top-N, EXAM, MAP, MPS, LIL, cumulative "score" | Top-1/5/10, MRR, EXAM, rank; overall + **expressible subset** + bootstrap 95% CIs |
| Protocol | per-fault, independent (no learned model); MUSE/Metallaxis same fixture | **leave-one-bug-out** for ML-PMT; MBFL-real/SBFL per bug; same covered universe |
| Cost | MUSE 14,557 mutant runs/version; Python MBFL **15,774 s/bug** avg (Rezaalipour), Java ~4,800 s/bug; 313 BugsInPy ≈ 5 CPU-months | 39-bug BugsInPy build ≈ **5 h @4 workers** (237,158 pairs; P2.10), QuixBugs ≈ 6 min; ML-PMT inference cheap |
| Scale | Siemens 131, SIR 40, Defects4J 395/854/438/203/144/337, BugsInPy 135 | BugsInPy **39** (3 projects) + QuixBugs **20** |

**Gaps (updated after P2.10):** MUSE baseline added (`muse_ranking`; see RESULTS_HISTORY P2.5); the kill oracle is pass/fail-only; predicted aggregation is mean-prob; rank ordering unified in P2.6 (`sort_ranking`); current rebuilt corpus MBFL-real 0.266 all / 0.751 expr, MUSE 0.245 / 0.671; static propagation/observability features were tried in P2.7 (`features/flow.py`; pair-model and stage-2): **no robust lift**, not adopted. Java/Defects4J adapter, 10-bug v2 eval, and corrected patch-direction estimate are on `java-defects4j` (P2.8–P2.9).

---

## 3. What to change / align (recommendations before Block 4)

1. **Add the MUSE baseline** (cheap): from `baseline_test_result` +
   `outcome_changed` compute `F^k` (fail→pass) and `P^k` (pass→fail) per
   (line,test); score = `(F^k − P^k·ΣF/ΣP)/|F|`, line = mean over mutants.
   Gives a fair Metallaxis-vs-MUSE comparison on our corpora (and on Defects4J).
2. **Revisit sampling** in light of SIMFL: our default `stratified_floor` is the
   kind SIMFL found **harmful**; measure `uniform` vs `stratified_floor` at our
   caps (300/400/200) on expressible subsets. Also report cap sensitivity.
3. **Passing-test cap sensitivity** (`_PASSING_CAP=6`): MUSE's p2f denominator
   and Metallaxis `p` use passing tests; too few passing tests can bias both.
   Test with a larger passing sample on a subset.
4. **Omission handling**: adopt the literature convention (mark the following
   statement, or rank insertion gaps from Block 2) instead of dropping pure-add
   bugs; unify with gap ranking.
5. **Kill definition**: our `outcome_changed` is binary pass/fail only. If we
   want true Metallaxis semantics, record richer test outcomes (failure
   message/stack) — or state clearly we implement pass/fail Metallaxis.
6. **Operator mapping for Java/Defects4J**: map our 23 families onto Major/PIT
   operators; the historical BugsInPy v6 corpus used only 19 (rebuilt P2.10 uses
   the full engine), and Proteum/PIT cover C/Java idioms we lack.
7. **Cost story**: Python MBFL is ~4.4 h/bug (literature); ML-PMT inference is
   seconds — quantify and foreground this in the Part-2 paper. Defects4J is the
   aligned, feasible target (Block 3 corrected: ~33 % local-edit / 69 %
   mutable changed line, literature coupling 51–81 % vs our 26 %).
8. **Report expressible subset + CIs** (already our convention) and keep the
   filter fault-blind — matches the "mutable bug" finding of Rezaalipour & Furia.

---

## 4. Quick reference — references

- Papadakis & Le Traon, STVR 2015, *Metallaxis-FL*; ISSTA 2014, *Selective mutation*.
- Moon, Kim, Kim, Yoo, ICST 2014, *Ask the Mutants (MUSE)*.
- Titcheu Chekam, Papadakis, Le Traon, 2016, *Assessing and Comparing MBFL*.
- Pearson et al., 2016/2017, *Evaluating & improving FL*.
- Allamanis, Barr, Just, Sutton, 2016, *Tailored Mutants Fit Bugs Better*.
- Gopinath et al., ICSE 2016, *On the limits of mutation reduction*.
- Liu et al., QRS 2017 *SOME*; Ting et al., 2020 *HMER*.
- Xu, Zou, Xue, ICSME 2020, *FLIP*.
- Laurent, Gaffney, Ventresque, ICSTW 2022, *Re-visiting coupling with Defects4J 2.0*.
- *How Closely are Common Mutation Operators Coupled to Real Faults*, 2023.
- Wang et al., STVR 2024, *A Systematic Exploration of MBFL Formulae / BLMu*.
- Xing et al., 2025, *Revisit the Intuition of MBFL in Real-world Programs*.
- Rezaalipour & Furia, EMSE 2024, *An Empirical Study of FL in Python Programs*.
- SIMFL, KAIST 2019/2021, *Ahead of Time MBFL using Statistical Inference*.
