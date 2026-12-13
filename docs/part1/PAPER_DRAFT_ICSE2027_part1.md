> **Superseded.** The canonical AST 2027 short-paper source is [`docs/draft.tex`](draft.tex). This Markdown file is the earlier ICSE-oriented draft; its results and framing are outdated.

# Predicting Test–Mutant Outcomes for Low-Cost Fault Localization: An Empirical Study

**Anonymous short-paper draft — ICSE 2027**

## Abstract

Mutation-based fault localization (MBFL) can outperform spectrum-based fault localization (SBFL) because it observes how synthetic faults change test outcomes rather than relying only on coverage. Its cost is prohibitive: every mutant must be executed against the test suite. We study whether the behavioural signal can be recovered without executing candidate mutants. ML-PMT predicts per-test pass/fail flips from mutation-site features and baseline coverage, then aggregates predicted flips with a Metallaxis-style formula. On 39 BugsInPy bugs (78 versions, 21,616 mutants, 236,013 test–mutant pairs, 311 fault lines), the pair model is discriminative (ROC AUC 0.828, average precision 0.474), yet predicted mutation scores do not beat SBFL in aggregate: SBFL reaches MRR 0.452–0.454, ML-PMT 0.306–0.339, and real MBFL 0.314. The reason is expressibility: only 10 of 39 faults contain a mutant that flips a failing test. On that subset real MBFL leads (MRR 0.785), a learned two-stage ranker reaches 0.654, and SBFL 0.617. ML-PMT is therefore a cheap approximation of a behavioural signal, because it requires only two test-suite runs instead of roughly 275, but it cannot manufacture signal that the operators cannot express.

**Index Terms—** fault localization, mutation testing, predictive mutation testing, empirical study, Python

## 1. Introduction

Fault localization (FL) ranks program entities by their likelihood of containing a defect. SBFL needs one coverage run: it compares failing and passing coverage using formulas such as Tarantula [1] or Ochiai [2]. Its weakness is well known: when failing tests execute most of a file, coverage barely separates the fault line from its neighbours.

MBFL adds a behavioural signal. It mutates the program and asks which mutants change test outcomes; lines whose mutants perturb failing tests are considered suspicious [3], [4]. MBFL can be more precise, but it executes every mutant against the full suite. On our corpus the mean buggy version has 275 mutants, so localizing one bug costs hundreds of suite runs—paid again for every bug.

This paper asks whether that signal can be predicted instead of measured. ML-PMT trains a classifier on historical `(source version, mutant, test)` triples to estimate the probability that a test's pass/fail outcome flips under a mutant. At inference it runs the unmutated program once for baseline results and once for coverage, generates candidate mutants without executing them, predicts flips, and ranks lines with a Metallaxis-style formula. The premise is standard: lines whose synthetic mutants are predicted to perturb failing tests are more likely to hold the fault. The question is whether it survives when the perturbation is predicted rather than observed.

Our results are deliberately mixed. Prediction is learnable, but downstream ranking does not beat SBFL overall. The explanation is *expressibility*: if no mutant on the fault line flips a failing test, no predictor can create the missing signal. On the minority of faults where such a mutant exists, mutation-based ranking, real and predicted, is strong. We contribute: an end-to-end, reproducible ML-PMT pipeline for Python with a 19-family LibCST engine, sandboxed pytest execution and per-test coverage, a gradient-boosted pair model, and two line-scoring strategies; a leave-one-bug-out study on 39 BugsInPy bugs with SBFL, real MBFL, and hybrid baselines; and an expressibility analysis and measurement checks that explain when the signal helps.

## 2. Background and Related Work

**SBFL and MBFL.** SBFL treats a program spectrum as a matrix of tests and covered entities. For line $l$, let $a$ be failing tests covering $l$, $b$ passing tests covering $l$, $c$ failing tests not covering $l$, and $e$ passing tests not covering $l$. Ochiai [2] scores $a/\sqrt{(a+b)(a+c)}$; Tarantula [1] normalizes failing and passing coverage ratios. Both are inexpensive and competitive [7]. MBFL replaces coverage with mutation behaviour: Moon et al. [3] localize using mutant kills, while Metallaxis [4] applies an SBFL-style formula to mutated and unmutated outcomes. The signal is richer, but cost grows with the number of mutants.

**Predictive and learned FL.** Predictive mutation testing [8] learns whether a mutant is killed without executing it, typically to prioritize or skip mutants. Our target differs: we predict the *per-test* outcome flip, because a line score depends on which tests change, not merely whether the suite detects a mutant. Learning-based FL has used coverage and spectra (e.g., DeepFL [9]); ML-PMT conditions on mutation-site features and uses coverage only as context. BugsInPy [11] and Defects4J [10] provide real faults; we use BugsInPy because our engine operates on Python.

**Positioning.** This is not a claim that prediction replaces mutation testing. It is an empirical test of a cost reduction: move mutant execution from inference into a one-time training pass, and ask what remains of MBFL's advantage. The answer depends on a property of the fault and the operator set, which we make explicit.

## 3. ML-PMT

### 3.1 Overview

ML-PMT has four stages (Figure 1). A LibCST [13] transformer generates candidate mutants and records their line, operator, and syntactic context. An execution runner measures per-test outcomes and coverage on the unmutated program. A feature extractor joins mutation metadata with coverage and baseline results. A pair model predicts outcome-change probabilities, and a ranker converts them into line suspiciousness. No candidate mutant is executed at inference.

> **[FIGURE 1 HERE — Pipeline architecture.]** Suggested content: source + tests → LibCST generation → baseline pytest + coverage → feature rows → pair model → line aggregation → ranked lines; separate one-time training from per-bug inference.

### 3.2 Mutants, Execution, and Labels

The engine covers 19 operator families: arithmetic (MOR), bitwise (BOR), relational (ROOR), conditional (COR), condition removal (CBR), augmented assignment (ASR), unary insertion/removal (UOI), negation (NOTR), literal constants (LCR), string/regex perturbation (SCP), index perturbation (INX), argument removal/swap (AAR/ARC) and shifting (SVR), attribute removal (ATTR), variable replacement (LVR), return replacement (RTR), condition constant replacement (CDR), and membership expansion (EXM). Operators are attributed to the operator token's line, so a multi-line boolean expression localizes to the changed operand or connective. Mutants that serialize to the original or duplicate an earlier mutant are dropped.

We mutate files changed by the fix and sample at most 300–400 mutants per file with a deterministic, fault-agnostic strategy: one mutant per mutatable line first, then deeper per line. Each mutant runs in a disposable sandbox with a fixed hash seed and isolated `HOME`; tests run twice and unstable cells are dropped. A pair is labelled 1 when a test's pass/fail result differs between the faulty program and the mutant. This deliberately redefines "killed": a failing test that stays failing is 0, because the mutation did not perturb the observable outcome. Only flips carry signal; Section 7 discusses the consequence.

### 3.3 Pair Model and Features

Each row contains `mutation_type`, `mutated_operator`, `replacement_operator`, `ast_depth`, `parent_node_type`, `test_covers_mutation`, and `baseline_test_result`; raw test identifiers are excluded to prevent memorization. Categorical features are ordinally encoded and numeric features pass through. The classifier is a histogram-based gradient-boosted tree (scikit-learn [12]; 200 iterations, learning rate 0.08, depth 3) with inverse-class-frequency weights. Ordinal encoding beats one-hot: in leave-one-bug-out an unseen operator pair would become an all-zero vector, whereas ordinal splits can still separate operators.

### 3.4 From Pair Probabilities to Line Scores

Let $q_{m,t}$ be the predicted probability that test $t$ flips under mutant $m$. Multiple mutants on a line are collapsed per test by their mean, $q_{l,t} = \frac{1}{|M_l|}\sum_{m\in M_l} q_{m,t}$, avoiding dominance by densely mutated lines. Let $F$ be the number of failing baseline tests, $f_l=\sum_{t\in T_F} q_{l,t}$ the failing-test mass, and $p_l=\sum_{t\in T_P} q_{l,t}$ the passing-test mass. Then

$$S(l)=\frac{f_l}{\sqrt{F\,(f_l+p_l)}},$$

the Metallaxis adaptation of Ochiai with real flips replaced by predicted probabilities. Passing-test flips appear only in the denominator and reduce a line's score.

We also evaluate a two-stage ranker: the pair model collapses into line features (failing/passing mass, mutant count, coverage counts, probability extremes, and Ochiai, Tarantula, and DStar scores), and a random forest learns $P(\text{fault}\mid\text{features})$. It uses *nested* leave-one-bug-out: each training bug's features come from a pair model that has not seen that bug. Without nesting the ranker trains on unrealistically clean in-sample probabilities and its accuracy is inflated.

### 3.5 Baselines and Hybrid

SBFL-Ochiai and SBFL-Tarantula rank every covered line in the fault files. MBFL-real uses the same mutants as ML-PMT but replaces $q_{m,t}$ with the executed flip label. The hybrid takes the maximum of min–max normalized SBFL-Ochiai and predicted mutation scores over the full covered universe, so non-mutant lines keep their coverage score. We report mutation-only and full-universe variants where relevant.

## 4. Study Design

We ask: **RQ1 (Prediction)**—can a static/coverage-feature model predict per-test flips on unseen bugs? **RQ2 (Localization)**—does the predicted mutation signal improve ranking over SBFL and real MBFL? **RQ3 (Moderators)**—when does the signal help, and does expressibility explain the difference? **RQ4 (Cost)**—what execution cost does ML-PMT incur?

We use 39 bugs from BugsInPy [11] across `tqdm`, `thefuck`, and `black`, each with buggy and fixed versions (78 versions). Fault lines come from the fix diff: every line removed or changed by the fix is a known fault line, and a bug is found if any fault line is ranked. Only bug-related failing tests are kept (fail on buggy, pass on fixed), fixed versions have no failing baseline tests, and the baseline is computed once per version. Table 1 summarizes the corpus.

**Table 1. Benchmark corpus.** Pairs are test–mutant rows; mutants are distinct generated mutants; expressible counts bugs with at least one fault-line mutant that flips a failing test.

| Project | Bugs | Versions | Pairs | Mutants | Fault lines | Expressible | Tests/version | Flip rate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| tqdm | 7 | 14 | 113,709 | 6,332 | 24 | 1 | 13.3 | 0.123 |
| thefuck | 16 | 32 | 54,079 | 5,831 | 39 | 8 | 8.4 | 0.232 |
| black | 16 | 32 | 68,225 | 9,453 | 248 | 1 | 7.1 | 0.119 |
| **Total** | **39** | **78** | **236,013** | **21,616** | **311** | **10** | **8.7** | **0.147** |

The corpus is imbalanced (14.7% of pairs flip) and operator frequencies are uneven: variable replacement and unary insertion account for more than half of all mutants.

Every bug is held out with both versions removed from training. We report Top-1, Top-5, mean reciprocal rank (MRR), and EXAM (fraction of ranked lines inspected before the first fault line). Paired MRR intervals use 10,000 bootstrap resamples over bugs. The same covered-line universe is used within a bug; mutation-only methods rank only mutant-bearing lines, and full-universe variants are reported separately. A bug is *expressible* if some fault-line mutant flips at least one failing baseline test. This uses executed labels, is independent of the model, and captures the maximum signal available to any mutation-only ranker.

The corpus build is deterministic: fault-agnostic sampling uses a seed derived from version and file, mutants run in disposable sandboxes with a fixed `PYTHONHASHSEED`, and unstable cells are dropped. The project has 26 automated tests covering mutant validity, sampling determinism, labels, ranking, leakage, and scripts. The build takes roughly 7–8 hours on four workers; the committed corpus and lockfile make evaluation reproducible.

## 5. Results

### 5.1 RQ1: Prediction Is Learnable

On held-out bugs the pair model achieves ROC AUC 0.828, average precision 0.474, and Brier score 0.123. With a 14.7% positive rate, average precision is well above random ranking: mutation outcomes are learnable from static context and coverage. This is not a fault-location result—a high probability on an irrelevant mutant is still an error at the ranking layer, and a line with no flipping mutant has no positive pair to predict.

### 5.2 RQ2: Prediction Does Not Beat SBFL Overall

Table 2 (top) gives aggregate results. SBFL-Tarantula and SBFL-Ochiai are strongest (MRR 0.454 and 0.452), followed by the hybrid (0.407), the two-stage ranker (0.339), real MBFL (0.314), and fixed-formula ML-PMT (0.306). The paired MRR difference between SBFL-Tarantula and the two-stage ranker is +0.115 (95% CI [+0.014, +0.218]); between SBFL-Ochiai and predicted ML-PMT it is +0.146 [+0.042, +0.260]. SBFL's advantage is not a point-estimate accident.

The hybrid is *worse* than SBFL alone: max-fusion boosts mutant-bearing lines, but those lines are not necessarily the fault, and displacing coverage-ranked lines costs more than the boost gains. The two-stage ranker improves over the fixed formula (+0.033 MRR) but does not close the gap. Real MBFL is also below SBFL (0.314 vs 0.452), so prediction is not the sole problem: even executed mutation outcomes are weak here.

**Table 2. Fault-localization results (leave-one-bug-out).** Top: all 39 bugs. Bottom: 10 expressible bugs. Executions are test-suite runs per bug; MBFL executes every mutant.

| Method | Top-1 | Top-5 | MRR | EXAM | Exec./bug |
|---|---:|---:|---:|---:|---:|
| **All 39 bugs** | | | | | |
| SBFL-Tarantula | 0.333 | 0.564 | **0.454** | 0.181 | 1 |
| SBFL-Ochiai | 0.359 | 0.513 | 0.452 | 0.192 | 1 |
| Hybrid (SBFL + predicted) | 0.282 | 0.513 | 0.407 | 0.195 | 2 |
| ML-PMT two-stage | 0.256 | 0.385 | 0.339 | 0.406 | 2 |
| MBFL-real (Metallaxis) | 0.256 | 0.359 | 0.314 | 0.466 | ~275 |
| ML-PMT predicted | 0.231 | 0.333 | 0.306 | 0.410 | 2 |
| ML-PMT full-universe | 0.231 | 0.359 | 0.303 | 0.481 | 2 |
| **Expressible 10 bugs** | | | | | |
| MBFL-real (Metallaxis) | 0.700 | 0.900 | **0.785** | 0.141 | ~275 |
| ML-PMT two-stage | 0.500 | 0.800 | 0.654 | 0.205 | 2 |
| SBFL-Ochiai | 0.500 | 0.700 | 0.617 | 0.348 | 1 |
| SBFL-Tarantula | 0.400 | 0.800 | 0.600 | 0.305 | 1 |
| Hybrid (SBFL + predicted) | 0.400 | 0.700 | 0.569 | 0.355 | 2 |
| ML-PMT full-universe | 0.400 | 0.700 | 0.548 | 0.249 | 2 |
| ML-PMT predicted | 0.400 | 0.600 | 0.535 | 0.246 | 2 |

### 5.3 RQ3: Expressibility Explains the Split

Only 10 of 39 bugs are expressible, concentrated in `thefuck` (8 of 16), with one each in `tqdm` and `black`. On expressible bugs real MBFL is best (MRR 0.785, Top-1 0.700), two-stage ML-PMT reaches 0.654, and SBFL 0.617. The paired MBFL−SBFL difference is +0.168 (95% CI [+0.004, +0.364]); MBFL−two-stage is +0.131 [+0.004, +0.261]. With ten bugs these intervals are wide, and two-stage−SBFL (+0.037 [−0.150, +0.262]) is indistinguishable from zero. Mutation signals *can* help when the fault is expressible, but we do not establish a reliable advantage for predicted mutation over SBFL there.

The per-project view reinforces the mechanism. On `black`, which contributes 248 of 311 fault lines but only one expressible bug, SBFL reaches MRR 0.277 while two-stage ML-PMT reaches 0.022 and MBFL 0.035: the faults are algorithmic and structural, and the operators produce no flipping mutant on their fault lines. On thefuck, where half the bugs are expressible, methods converge (SBFL-Ochiai 0.745, two-stage 0.738, MBFL 0.714). The signal appears only where the operator set can express the fault; otherwise it adds noise.

> **[FIGURE 2 HERE — Per-bug effects.]** Suggested content: a dumbbell or paired dot plot, one row per bug, sorted by project and expressibility, showing fault-line rank (or reciprocal rank) under SBFL-Ochiai and ML-PMT two-stage, with a marker for MBFL-real; annotate the 10 expressible bugs.

### 5.4 RQ4: Cost

ML-PMT's advantage is execution count, not necessarily wall-clock time. Inference needs one baseline and one coverage run per bug; candidate mutants are generated and scored, not executed. MBFL-real needs roughly 275 mutant suite runs per bug, a reduction of about 139×; per-pair prediction is milliseconds. Training is amortized: the corpus build is the MBFL-real pass, run once over historical bugs.

The wall-clock benchmark is pessimistic for ML-PMT because it refits the model for every timed bug and includes generation. With a 60-mutant cap it reports MBFL-real 60.6 s, ML-PMT 68.9 s (15.9 s generation), and SBFL 3.0 s per bug. The cap under-represents MBFL's full-corpus cost; in deployment the model is trained once, so per-bug cost is two suite runs plus generation and inference.

**Table 3. Inference cost per localized bug.** Counts are test-suite executions; ML-PMT and hybrid also generate mutants and run the model.

| Method | Baseline runs | Coverage runs | Mutant runs | Model |
|---|---:|---:|---:|---|
| SBFL | 0 | 1 | 0 | none |
| ML-PMT (fixed) | 1 | 1 | 0 | pair model |
| ML-PMT (two-stage) | 1 | 1 | 0 | pair + line model |
| Hybrid | 1 | 1 | 0 | pair model |
| MBFL-real | 1 | 0 | ~275 | none |
| Training (one-time) | 78 | per fault file | 21,616 | fit once |

### 5.5 A Controlled Check and Its Limits

We also built a synthetic diffuse-coverage benchmark in which every test covers the fault line. ML-PMT trained leave-one-out reaches MRR 1.000 and SBFL-Ochiai 0.263; real MBFL reaches 0.840. This isolates the mechanism: when coverage is uninformative and a mutant can flip a failing test, the mutation signal localizes the fault. It is not evidence of transfer—the modules were engineered so that, in most cases, only the fault line has a flipping mutant, and a model trained on BugsInPy transfers poorly (MRR 0.112). We treat this as an illustration of a regime, not a result about real projects.

> **[FIGURE 3 (OPTIONAL) HERE — Cost–quality plane.]** Suggested content: log-scale x-axis for test-suite executions per bug, y-axis for MRR, with points for SBFL, ML-PMT, hybrid, and MBFL; separate markers for all vs expressible bugs.

## 6. Future Work and Planned Extensions

Our results point to several concrete next steps.

**Expressibility-aware localization.** The first priority is to make expressibility an explicit input rather than a post-hoc explanation. We plan to (i) add operators for algorithmic and structural faults—multi-line dataflow changes, API/argument reordering, loop-bound and collection-shape mutations, and ML-specific tensor/shape faults; (ii) estimate per-bug operator coverage of failing-test-covered lines before ranking; and (iii) route each bug to SBFL, mutation-only scoring, or a conservative fusion based on that estimate. This turns the negative result into a decision procedure.

**Prediction and transfer.** We will test richer representations of the mutation site and test context—dataflow and type information, graph or sequence embeddings, and lightweight code-model features—while keeping the no-test-ID constraint. The poor transfer observed in Section 5.5 suggests that leave-one-project-out evaluation and domain adaptation are more informative than further tuning within these three projects.

**Evaluation at scale.** We plan to expand to more BugsInPy projects (and a second language) and to use verified, single-line fault labels where possible, so multi-line fixes do not inflate Top-k. We will report multiple seeds, bootstrap intervals for all main comparisons, and cost-aware metrics (e.g., time-to-first-fault under a fixed execution budget) rather than accuracy alone.

**Operationalization.** A deployable version needs incremental corpus updates, cached mutant generation, parallel CI execution, and a model registry so the trained pair model can be refreshed as projects evolve. We also plan to expose the line ranking and the estimated expressibility in a single report, so users can see when the mutation channel is trustworthy.

**Beyond localization.** Predicted per-test flips may also support other tasks: prioritizing tests that are sensitive to mutations, ranking repair candidates, and guiding test generation toward uncovered operator/fault combinations. We will evaluate these only after the localization and expressibility estimates are reliable.

## 7. Threats to Validity

*Internal.* Historical checkouts, old suites, coverage contexts, and subprocess execution create many failure modes. We mitigate with sandboxing, a fixed hash seed, repeated runs, flaky-cell removal, and leakage assertions, but residual flakiness is possible. Fault lines are diff lines, not verified causal lines; a multi-line fix can contain unrelated edits (one bug contributes 178 fault lines), and counting a bug as found if any line is ranked is generous.

*Construct.* Our outcome-change label excludes fail→fail mutants, unlike the standard kill definition. This is coherent for a ranking signal but not directly comparable to all published MBFL results. EXAM and Top-k also depend on the candidate universe; mutation-only methods rank fewer lines than SBFL, which can flatter or penalize them.

*External.* The study covers three Python projects and 39 bugs. The expressibility rate is a property of this operator set and these faults; other languages, projects, or operators may differ. The synthetic diffuse benchmark is constructed, not sampled from real projects, and training/testing stay within the same three projects (leave-one-bug-out), so cross-project transfer remains open.

*Statistical.* Each configuration uses one deterministic seed and 39 bugs. We report bootstrap intervals for main paired comparisons, but the expressible subset has only ten bugs, so intervals are wide. Multiple comparisons are not corrected; read the results as effect sizes with uncertainty, not significance claims.

## 8. Conclusion

We studied whether per-test mutant outcomes can be predicted well enough to give MBFL's behavioural signal at SBFL-like execution cost. The prediction task is learnable, but the downstream localization advantage is bounded by expressibility. On 39 BugsInPy bugs, SBFL is the strongest method overall; real MBFL leads only on the 10 bugs where a fault-line mutant flips a failing test, and the predicted two-stage ranker is intermediate there. ML-PMT reduces test-suite executions by roughly two orders of magnitude relative to real MBFL, and it is a useful behavioural feature when the fault class is expressible. The broader lesson is that predictive FL should be evaluated against the expressiveness of its mutation operators, not only against the accuracy of its classifier.

## References

[1] J. A. Jones, M. J. Harrold, and J. Stasko, "Visualization of test information to assist fault localization," in *Proc. ICSE*, 2002, pp. 467–477.

[2] R. Abreu, P. Zoeteweij, and A. J. C. van Gemund, "On the accuracy of spectrum-based fault localization," in *Proc. TAIC PART*, 2007, pp. 89–98.

[3] S. Moon, Y. Kim, M. Kim, and S. Yoo, "Ask the mutants: Mutating faulty programs for fault localization," in *Proc. ICSE*, 2014, pp. 153–164.

[4] M. Papadakis and Y. Le Traon, "Metallaxis-FL: Mutation-based fault localization," *Software Testing, Verification and Reliability*, vol. 25, no. 5–7, pp. 605–628, 2015.

[5] Y. Jia and M. Harman, "An analysis and survey of the development of mutation testing," *IEEE Trans. Software Eng.*, vol. 37, no. 5, pp. 649–678, 2011.

[6] M. Papadakis, M. Kintis, J. Zhang, Y. Jia, Y. Le Traon, and M. Harman, "Mutation testing advances: An analysis and survey," *Advances in Computers*, vol. 112, pp. 275–378, 2019.

[7] W. E. Wong, R. Gao, Y. Li, R. Abreu, and F. Wotawa, "A survey on software fault localization," *IEEE Trans. Software Eng.*, vol. 42, no. 8, pp. 707–740, 2016.

[8] J. Zhang, Z. Wang, L. Zhang, D. Hao, L. Zang, and L. Zhang, "Predictive mutation testing," *IEEE Trans. Software Eng.*, vol. 45, no. 9, pp. 898–918, 2019.

[9] X. Li, W. Li, Y. Zhang, and L. Zhang, "DeepFL: Integrating multiple fault diagnosis dimensions for deep fault localization," in *Proc. ISSTA*, 2019, pp. 169–180.

[10] R. Just, D. Jalali, and M. D. Ernst, "Defects4J: A database of existing faults to enable controlled testing studies for Java programs," in *Proc. ISSTA*, 2014, pp. 437–440.

[11] R. Widyasari, S. Q. Sim, C. Lok, H. Qi, J. Phan, Q. Tay, C. Tan, F. Wee, J. Tan, E. L. Ouh, and D. Lo, "BugsInPy: A database of existing bugs in Python programs to enable controlled testing and debugging studies," in *Proc. ESEC/FSE*, 2020, pp. 1556–1560.

[12] F. Pedregosa et al., "Scikit-learn: Machine learning in Python," *Journal of Machine Learning Research*, vol. 12, pp. 2825–2830, 2011.

[13] Meta Open Source, "LibCST: A concrete syntax tree parser for Python," https://github.com/Instagram/LibCST.

---

### Drafting notes (remove before submission)

- **Length:** the body is approximately 3,200 words of prose plus three tables (about 3,600 words total), intended for a 4-page IEEEtran short paper. Confirm the ICSE 2027 CFP for the reference allowance and the anonymity policy.
- **Figures to add:** Figure 1 (architecture) is required for clarity; Figure 2 (per-bug effects) carries the main evidential weight; Figure 3 is optional if space is tight.
- **Data provenance:** Table 1 is computed from `data/pairs.csv` and `data/fault_labels.csv`; Tables 2–3 and the per-project numbers are from `artifacts/pipeline_v6.log` (v6 clean corpus). The bootstrap intervals were computed from the per-bug ranks in that log.
- **Claims to re-check before submission:** the exact ICSE 2027 page limit; the citation details for [8]; and whether the final version should report all 39 bugs or the expressible subset as the primary analysis.
