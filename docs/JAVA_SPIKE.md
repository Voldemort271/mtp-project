# Java / Defects4J spike — environment, adapter, and validation

Branch: `java-defects4j`. Scope: verify the toolchain and run 1–2 Defects4J
bugs end-to-end through the generic corpus builder before investing in a full
Java corpus build.

## Local toolchain (no system packages; everything under `benchmarks/work/`)

| Tool | Location | Notes |
|---|---|---|
| JDK 11 | `benchmarks/work/_tools/jdk-11.0.33.1+1` | Defects4J 3.0.1 requires Java 11; system Java is 21 JRE only |
| Perl modules | `benchmarks/work/_tools/perl5` | installed with local `cpanm`: DBI, DBD::CSV, JSON, JSON::Parse, String::Interpolate |
| Major 3.0.1 | `benchmarks/work/_defects4j_framework/major` | downloaded + patched per `init.sh` |
| JaCoCo | `benchmarks/work/_tools/org.jacoco.*-0.8.12-*.jar` | per-test line coverage |
| Per-test runner | `benchmarks/work/_tools/java/PerTestRunner.java` | runs JUnit 4 `Class::method` tests |
| Project repo | `benchmarks/work/_defects4j_framework/project_repos/commons-lang.git` | selective mirror clone of apache/commons-lang (the full `defects4j-repos-v3.zip` is 600 MB and was aborted) |

Required environment for every Defects4J command:

```bash
cd benchmarks/work/_defects4j_framework
export JAVA_HOME="$PWD/../_tools/jdk-11.0.33.1+1"
export PATH="$JAVA_HOME/bin:$PATH"
export PERL5LIB="$PWD/../_tools/perl5/lib/perl5"
```

`project_repos/README` (first line must contain "Defects4J version 3") and the
empty `framework/lib/test_generation/generation` / `framework/lib/build_systems/gradle/{dists,deps}`
directories were created to satisfy Defects4J's startup checks; EvoSuite/Randoop/gradle
downloads are not needed for Lang.

## Verified commands on Lang-1

| Step | Command | Result |
|---|---|---|
| checkout | `defects4j checkout -p Lang -v 1b -w ...` | OK |
| compile | `defects4j compile -w .` | OK (Major's bundled ant) |
| test | `defects4j test -r -w .` | OK; 173 tests, 1 failing `NumberUtilsTest::TestLang747` |
| coverage | `defects4j coverage -w . -r` | OK; aggregate 98.1% line / 87.3% condition (Cobertura) |
| mutation generation | `defects4j mutation -w . -t <passing test>` | OK; generates `.classes_mutated` + `mutants.log` (898 mutants on `NumberUtils`) |

## Key findings / constraints for the Java adapter

1. **Defects4J's `mutation` command cannot evaluate buggy versions with failing
   tests.** `mutation.test` uses `haltonfailure="true"`, and the documented
   workaround (`haltonfailure="false"`) excludes failing tests — but MBFL needs
   fail→pass flips from those failing tests. Solution landed in the adapter:
   generate mutants with Defects4J/Major, then run Major's Ant JUnit analyzer
   directly with `exportKillMap=true`, `excludeFailingTests=false`,
   `testOrder=sort_methods` and `includeMutantsFile` (stratified sampling).
   `covMap.csv` (mutant reached by test) + `killMap.csv` (test fails on mutant)
   recover per-(mutant,test) outcomes including fail→pass flips for a
   baseline-failing test (covered + not killed => mutant passes).
2. **Per-test coverage** is collected with the JaCoCo agent via a small
   `PerTestRunner` per selected test; coverage is cached in
   `mlpmt_coverage.json` in each sandbox and supplies `test_covers_mutation`
   with the same line-coverage semantics as the Python pipeline.
3. **Defects4J `src.patch` is the reverse diff (fixed -> buggy).** Checkout
   derives the buggy revision by applying it to the fixed revision. Fault-line
   extraction must diff the buggy and fixed checkouts directly; pure insertions
   in the fix mark the following mutable buggy statement. This also corrected
   `scripts/estimate_defects4j_expressibility.py` (P2.8): 33% local-edit / 69%
   mutable changed-line token / 29% pure omissions (was 42% / 98% / 2% under
   the inverted parse).
4. **Full Defects4J init is heavy (~600 MB zip + test-gen tools).** Selective
   setup (one bare project repo + Major + JDK 11 + Perl modules + JaCoCo) is
   enough for Lang and is cheap to script for other projects as needed.

## Adapter boundary and spike run

- `adapters/base.py` — `VersionContext` + `BenchmarkAdapter` protocol.
- `adapters/builder.py` — generic corpus builder (parallel version tasks,
  checkpoints, pair/fault CSV output) driven by an adapter.
- `adapters/python_bugsinpy.py` — Python/BugsInPy implementation;
  `scripts/build_bugs.py` is a thin compatibility wrapper.
- `adapters/java_defects4j.py` — Defects4J implementation (checkout/compile,
  test selection preferring passing tests from failing test classes, diff-based
  fault lines, Major mutant generation + kill/cov matrix, JaCoCo per-test
  coverage).
- `scripts/java_spike.py` / `mlpmt.py java-spike` — CLI runner.

Spike command and log (Lang-1 + Lang-27, 3 passing tests cap, 2000 mutants cap):

```bash
uv run python scripts/mlpmt.py java-spike \
  --bugs Lang-1,Lang-27 --pass-cap 3 --max-mutants 2000 \
  --out artifacts/java_spike > artifacts/logs/java_spike.log 2>&1
```

Output: `artifacts/java_spike/pairs.csv` — **9,976 rows**, 4 source versions,
13 fault lines. Observed `outcome_changed`:

| Version | baseline fail → changed | baseline pass → changed |
|---|---|---|
| Lang-1 | 0 | 10 |
| Lang-1-fixed | — | 33 |
| Lang-27 | 4 (fail→pass flips captured) | 13 |
| Lang-27-fixed | — | 117 |

Lang-1 and Lang-14 (probed earlier) had no bug-related failing test flipped by
a first-order fault-line mutant, consistent with the corrected estimate's 29%
pure-omission share; Lang-27 validated fail→pass capture on the failing test.

## Step-1 hardening (multi-project support)

- **Project bootstrap**: `_PROJECT_REPOS` maps Defects4J project ids to upstream
  git URLs; `_ensure_repo` mirrors a project's bare repo on first checkout.
  Verified checkout+compile on `Lang`, `Csv`, `Codec`, `Compress`, `Gson`
  (cloned locally on demand).
- **Java AST features**: `adapters/java_tools/AstFeatures.java` + JavaParser
  jar derive real `ast_depth` / `parent_node_type` from each mutant's
  `(line, absolute offset)` in `mutants.log` (no more `0/Unknown` placeholders).
- **Robust test runner**: `adapters/java_tools/PerTestRunner.java` falls back
  to a filtered class run for parameterized/custom JUnit runners; Major test-Map
  supports class-only and parameterized test ids; Ant build handles class-only
  `<test>` elements.
- **Per-test coverage sidecar**: JaCoCo coverage is cached per version under
  `benchmarks/work/_java/_coverage_cache/` and exported as
  `coverage.csv` (`source_version,test_id,file,line_number`) alongside the
  pair/fault CSVs for SBFL evaluation. Main-class directory is detected from
  `cp.test` rather than assuming `target/classes`.
- **Stability guard**: baseline relevant-test runs repeat until two results
  agree (majority vote up to 3 runs), and the Major mutant matrix repeats until
  two runs agree; inconsistent cells are dropped and reported as flaky cells.
- **Helper toolchain bootstrap**: JaCoCo/JUnit/JavaParser jars and helper
  `.java` sources compile on first use from `adapters/java_tools/` (downloads
  jars under `benchmarks/work/_tools/`).
- **Line-floor sampling**: default stratified mutant sampling gives every
  candidate line at least one mutant (even when candidate lines exceed the
  numeric budget), then deepens round-robin to `max_mutants`; large files can no
  longer silently drop whole lines (and the fault line) from the corpus.
- **Broadened Major operators** (`MLPMT_JAVA_BROAD_MUTATION=1` default):
  enables `LIT(STRING)`, `DEL(RETURN/CONT/BREAK)` in Defects4J's Major template
  and adds `EVR` via `defects4j mutation -m`, alongside the default
  `AOR/LOR/SOR/COR/ROR/ORU/LVR/STD`. Set `MLPMT_JAVA_BROAD_MUTATION=0` to use
  the stock Defects4J operator set.
- **Expressibility reporting**: evaluation now reports strict fault-line
  expressibility, nearby (±5 lines) expressibility, and any-line fail→pass
  flips (upper bound) alongside the strict metric; evaluation builds can raise
  the mutant cap (or set it high) so expressibility is measured over all
  generated mutants rather than a capped sample.
- **Full-universe ranking**: `evaluate-java` reports both the mutant-line
  ranking and the full covered-line universe (SBFL floor applied via
  `apply_full_universe_floor`), so lines without a sampled mutant remain
  rankable for mutation methods too.
- **Auto-cleanup after successful runs**: `java-spike` deletes disposable
  `benchmarks/work/_java/{sandboxes,checkouts}/` after a successful build
  (pass `--keep-workspace` to retain them). Checkpoints, coverage cache, and
  corpus outputs are kept for quick reruns and evaluation.

Validated on Csv-1: 540 rows, 3 tests, coverage sidecar 1,030 rows, real AST
depth/parent types populated (`BinaryExpr`, `IfStmt`, `MethodCallExpr`, ...).

## Step 2 — 10-bug evaluation (done, v2 fairness fixes)

Built a 10-bug subset across 5 first-wave projects (Lang-16/21, Csv-1/11,
Codec-3/7, Compress-19/32, Gson-13/15). The first capped run showed 2/10
strict expressibility, but diagnostics revealed two fault lines were outside
the 300-mutant budget and a capped candidate set undercounts flips. V2 fixes:
line-floor sampling (every candidate line gets a mutant), broadened Major
operators (`LIT(STRING)`, `DEL(RETURN/CONT/BREAK)`, `EVR`), uncapped evaluation
build (`--max-mutants 100000`), and strict/nearby/any-line expressibility plus
full-universe floor reporting.

Final v2 build: ~12 min with 3 workers; `artifacts/java_step2_v2/` has
115,469 pair rows (20 source versions), all 10 fault lines sampled, coverage
sidecar. Strict expressibility **3/10 (30%)** (Codec-7, Compress-19, Gson-13),
nearby/any-line **4/10 (40%)**. Mutant-line overall MRR: MBFL 0.285,
ML-PMT 0.098, SBFL-ochiai/Hybrid 0.179, Tarantula 0.088 (CIs overlap);
expressible MRR: MBFL 0.833, SBFL/Hybrid 0.381, ML-PMT 0.162. See
`RESULTS_HISTORY.md` (P2.9) and logs `artifacts/logs/java_step2_v2_build.log`,
`artifacts/logs/java_step2_v2_eval.log`.

Next: scale to a 50-bug stratified subset (using the university/cloud machine
for heavy builds), then merge this branch into `main` periodically.
