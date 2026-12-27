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

Next: scale the spike to a 50-bug stratified subset (using the university/cloud
machine for heavy builds), add SBFL/ML-PMT evaluation on the Java pairs, and
merge this branch into `main` periodically.
