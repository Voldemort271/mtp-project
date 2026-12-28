"""Streamlined entry point for the ML-PMT pipeline and companion benchmarks.

Usage:
    python scripts/mlpmt.py setup              # provision the BugsInPy environment
    python scripts/mlpmt.py build              # build the BugsInPy corpus
    python scripts/mlpmt.py build-quixbugs     # build the QuixBugs corpus
    python scripts/mlpmt.py status             # corpus/model status
    python scripts/mlpmt.py train              # fit and save a model
    python scripts/mlpmt.py evaluate           # leave-one-bug-out (BugsInPy)
    python scripts/mlpmt.py evaluate-quixbugs  # localization on QuixBugs
    python scripts/mlpmt.py pairs              # pair-prediction metrics
    python scripts/mlpmt.py baselines          # SBFL / real-MBFL comparison
    python scripts/mlpmt.py benchmark          # exact wall-clock timing
    python scripts/mlpmt.py diffuse            # diffuse-coverage benchmark
    python scripts/mlpmt.py experiments        # aggregation/calibration/repair
    python scripts/mlpmt.py omission           # mine/classify omission faults
    python scripts/mlpmt.py d4j-estimate       # Defects4J expressibility estimate
    python scripts/mlpmt.py java-spike         # Java/Defects4J spike corpus build
    python scripts/mlpmt.py evaluate-java      # Java SBFL/MBFL/ML-PMT evaluation
    python scripts/mlpmt.py compare            # compare model configurations
    python scripts/mlpmt.py run-all            # train -> evaluate -> baselines -> timing
    python scripts/mlpmt.py localize ...       # rank lines for a new buggy program
    python scripts/mlpmt.py demo               # synthetic smoke demo
    python scripts/mlpmt.py test               # run the project test suite

Each mode delegates to the focused script that implements it, so the
fine-grained scripts remain the source of truth.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from _common import PROJECT_ROOT, run_script

SCRIPTS = PROJECT_ROOT / "scripts"
DATA = PROJECT_ROOT / "data"
ARTIFACTS = PROJECT_ROOT / "artifacts"
DEFAULT_MODEL = ARTIFACTS / "model.joblib"


def _run(script: str, *args: str) -> int:
    return run_script(script, *args, echo=True).returncode


def mode_setup(args) -> int:
    return _run("setup_benchmark.py", *(["--build"] if args.build else []))


def mode_build(args) -> int:
    command = ["--out", str(args.out), "--workers", str(args.workers)]
    if args.fresh:
        command.append("--fresh")
    return _run("build_bugs.py", *command)


def mode_build_quixbugs(args) -> int:
    command = ["--out", str(args.out)]
    if args.limit:
        command += ["--limit", str(args.limit)]
    return _run("build_quixbugs.py", *command)


def mode_status(args) -> int:
    pairs = DATA / "pairs.csv"
    faults = DATA / "fault_labels.csv"
    if pairs.exists() and faults.exists():
        import pandas as pd

        pairs_frame = pd.read_csv(pairs)
        faults_frame = pd.read_csv(faults)
        print(f"pairs.csv:        {len(pairs_frame)} rows, "
              f"{pairs_frame['source_version'].nunique()} source versions")
        print(f"fault_labels.csv: {len(faults_frame)} known fault lines across "
              f"{faults_frame['source_version'].nunique()} bugs")
        if DEFAULT_MODEL.exists():
            print(f"model.joblib:     saved ({DEFAULT_MODEL.stat().st_size / 1024:.0f} KiB)")
        else:
            print("model.joblib:     not trained yet (run 'mlpmt.py train')")
        qpairs = DATA / "quixbugs" / "pairs.csv"
        if qpairs.exists():
            qframe = pd.read_csv(qpairs)
            print(f"quixbugs:         {len(qframe)} rows, "
                  f"{qframe['source_version'].nunique()} source versions")
        return 0
    print("No corpus found at data/pairs.csv. Run 'python scripts/mlpmt.py setup' "
          "then 'python scripts/mlpmt.py build'.")
    return 1


def mode_train(args) -> int:
    command = [
        "train_model.py",
        "--pairs",
        str(args.pairs),
        "--output",
        str(args.output),
    ]
    if args.scoring:
        command += ["--scoring", args.scoring, "--faults", str(args.faults)]
    return _run(*command)


def mode_evaluate(args) -> int:
    command = [
        "evaluate_localization.py",
        "--pairs",
        str(args.pairs),
        "--faults",
        str(args.faults),
        "--seed",
        str(args.seed),
    ]
    if args.scoring:
        command += ["--scoring", args.scoring]
    return _run(*command)


def mode_evaluate_quixbugs(args) -> int:
    return _run(
        "evaluate_quixbugs.py",
        "--pairs",
        str(args.pairs),
        "--faults",
        str(args.faults),
    )


def mode_pairs(args) -> int:
    return _run(
        "evaluate_model.py",
        "--pairs",
        str(args.pairs),
        "--seed",
        str(args.seed),
    )


def mode_baselines(args) -> int:
    return _run(
        "evaluate_baselines.py",
        "--pairs",
        str(args.pairs),
        "--faults",
        str(args.faults),
        "--seed",
        str(args.seed),
    )


def mode_compare(args) -> int:
    return _run(
        "compare_models.py",
        "--pairs",
        str(args.pairs),
        "--seed",
        str(args.seed),
    )


def mode_benchmark(args) -> int:
    return _run("benchmark_time.py")


def mode_diffuse(args) -> int:
    return _run("evaluate_diffuse.py")


def mode_run_all(args) -> int:
    command = []
    if args.rebuild:
        command.append("--rebuild")
    if args.skip_benchmark:
        command.append("--skip-benchmark")
    return _run("run_all.py", *command)


def mode_experiments(args) -> int:
    if args.corpus == "quixbugs":
        pairs = args.pairs or DATA / "quixbugs" / "pairs.csv"
        faults = args.faults or DATA / "quixbugs" / "fault_labels.csv"
        label = args.label or "QuixBugs"
    else:
        pairs = args.pairs or DATA / "pairs.csv"
        faults = args.faults or DATA / "fault_labels.csv"
        label = args.label or "BugsInPy"
    return _run(
        "experiment_block1.py",
        "--pairs",
        str(pairs),
        "--faults",
        str(faults),
        "--label",
        label,
        "--bootstrap",
        str(args.bootstrap),
    )


def mode_omission(args) -> int:
    command = []
    if args.projects:
        command += ["--projects", args.projects]
    if args.out:
        command += ["--out", str(args.out)]
    if args.no_quixbugs:
        command.append("--no-quixbugs")
    return _run("mine_omission_faults.py", *command)


def mode_d4j_estimate(args) -> int:
    command = ["--d4j-root", str(args.d4j_root)]
    if args.out:
        command += ["--out", str(args.out)]
    if args.projects:
        command += ["--projects", args.projects]
    return _run("estimate_defects4j_expressibility.py", *command)


def mode_java_spike(args) -> int:
    command = ["--bugs", args.bugs, "--out", str(args.out)]
    command += ["--pass-cap", str(args.pass_cap)]
    command += ["--max-mutants", str(args.max_mutants)]
    command += ["--workers", str(args.workers)]
    if args.keep_workspace:
        command.append("--keep-workspace")
    return _run("java_spike.py", *command)


def mode_evaluate_java(args) -> int:
    command = [
        "--pairs",
        str(args.pairs),
        "--faults",
        str(args.faults),
    ]
    if args.coverage:
        command += ["--coverage", str(args.coverage)]
    if args.out:
        command += ["--out", str(args.out)]
    command += ["--seed", str(args.seed)]
    command += ["--bootstrap", str(args.bootstrap)]
    return _run("evaluate_java.py", *command)


def mode_localize(args) -> int:
    return _run(
        "localize.py",
        "--model",
        str(args.model),
        "--candidates",
        str(args.candidates),
        "--baseline-tests",
        str(args.baseline_tests),
        *(["--output", str(args.output)] if args.output else []),
    )


def mode_demo(args) -> int:
    return _run("demo.py")


def mode_test(args) -> int:
    return _run("run_tests.py", *args.pytest_args)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="mode", required=True)

    def add(name: str, help_text: str, handler, options=None):
        child = sub.add_parser(name, help=help_text, description=help_text)
        child.set_defaults(handler=handler)
        for option in options or ():
            option(child)
        return child

    add("setup", "Provision the BugsInPy benchmark environment.", mode_setup, [
        lambda p: p.add_argument("--build", action="store_true",
                                 help="also run the corpus build afterwards"),
    ])
    add("build", "Build the BugsInPy historical corpus.", mode_build, [
        lambda p: p.add_argument("--out", type=Path, default=DATA,
                                 help="output directory"),
        lambda p: p.add_argument("--workers", type=int, default=1,
                                 help="parallel workers for mutant execution (0 = auto)"),
        lambda p: p.add_argument("--fresh", action="store_true",
                                 help="discard cached per-version checkpoints"),
    ])
    add("build-quixbugs", "Build the QuixBugs corpus.", mode_build_quixbugs, [
        lambda p: p.add_argument("--out", type=Path, default=DATA / "quixbugs",
                                 help="output directory"),
        lambda p: p.add_argument("--limit", type=int, default=0,
                                 help="only build the first N programs (debug)"),
    ])
    add("status", "Show corpus and model status.", mode_status)
    add("train", "Fit and save a model from the corpus.", mode_train, [
        lambda p: p.add_argument("--pairs", type=Path, default=DATA / "pairs.csv"),
        lambda p: p.add_argument("--faults", type=Path, default=DATA / "fault_labels.csv"),
        lambda p: p.add_argument("--scoring", choices=["max", "two-stage"],
                                 help="scoring architecture (default: max)"),
        lambda p: p.add_argument("--output", type=Path, default=DEFAULT_MODEL),
    ])
    add("evaluate", "Leave-one-bug-out localization metrics (BugsInPy).",
        mode_evaluate, [
            lambda p: p.add_argument("--pairs", type=Path, default=DATA / "pairs.csv"),
            lambda p: p.add_argument("--faults", type=Path,
                                     default=DATA / "fault_labels.csv"),
            lambda p: p.add_argument("--seed", type=int, default=42),
            lambda p: p.add_argument("--scoring", choices=["max", "two-stage"],
                                     help="line scoring rule (default: max)"),
        ])
    add("evaluate-quixbugs", "Localization metrics on QuixBugs.", mode_evaluate_quixbugs, [
        lambda p: p.add_argument("--pairs", type=Path,
                                 default=DATA / "quixbugs" / "pairs.csv"),
        lambda p: p.add_argument("--faults", type=Path,
                                 default=DATA / "quixbugs" / "fault_labels.csv"),
    ])
    add("pairs", "Pair-prediction metrics (AUC/AP/Brier).", mode_pairs, [
        lambda p: p.add_argument("--pairs", type=Path, default=DATA / "pairs.csv"),
        lambda p: p.add_argument("--seed", type=int, default=42),
    ])
    add("baselines", "Compare against SBFL and real-execution MBFL.", mode_baselines, [
        lambda p: p.add_argument("--pairs", type=Path, default=DATA / "pairs.csv"),
        lambda p: p.add_argument("--faults", type=Path, default=DATA / "fault_labels.csv"),
        lambda p: p.add_argument("--seed", type=int, default=42),
    ])
    add("benchmark", "Run the exact wall-clock timing benchmark.", mode_benchmark)
    add("diffuse", "Run the diffuse-coverage benchmark.", mode_diffuse)
    add("experiments", "Run Block-1 architecture experiments with bootstrap CIs.",
        mode_experiments, [
            lambda p: p.add_argument("--corpus", choices=["bugsinpy", "quixbugs"],
                                     default="bugsinpy"),
            lambda p: p.add_argument("--pairs", type=Path),
            lambda p: p.add_argument("--faults", type=Path),
            lambda p: p.add_argument("--label"),
            lambda p: p.add_argument("--bootstrap", type=int, default=2000),
        ])
    add("omission", "Mine and classify omission faults (BugsInPy + QuixBugs).",
        mode_omission, [
            lambda p: p.add_argument("--projects", default="tqdm,thefuck,black",
                                     help="comma-separated BugsInPy projects"),
            lambda p: p.add_argument("--out", type=Path),
            lambda p: p.add_argument("--no-quixbugs", action="store_true"),
        ])
    add("d4j-estimate", "Estimate first-order expressibility of Defects4J fixes.",
        mode_d4j_estimate, [
            lambda p: p.add_argument(
                "--d4j-root", type=Path,
                default=PROJECT_ROOT / "benchmarks" / "work" / "_defects4j_framework"),
            lambda p: p.add_argument("--out", type=Path),
            lambda p: p.add_argument("--projects", default=""),
        ])
    add(
        "java-spike",
        "Build a small Java/Defects4J spike corpus.",
        mode_java_spike,
        [
            lambda p: p.add_argument(
                "--bugs",
                default="Lang-1",
                help="comma-separated Project-Bug list (e.g. Lang-1,Lang-27)",
            ),
            lambda p: p.add_argument(
                "--out",
                type=Path,
                default=ARTIFACTS / "java_spike",
                help="output directory",
            ),
            lambda p: p.add_argument("--pass-cap", type=int, default=6),
            lambda p: p.add_argument("--max-mutants", type=int, default=300),
            lambda p: p.add_argument("--workers", type=int, default=1),
            lambda p: p.add_argument(
                "--keep-workspace",
                action="store_true",
                help="keep sandboxes/checkouts after a successful build",
            ),
        ],
    )
    add(
        "evaluate-java",
        "Evaluate SBFL/MBFL/ML-PMT on a Java/Defects4J corpus.",
        mode_evaluate_java,
        [
            lambda p: p.add_argument(
                "--pairs", type=Path, required=True
            ),
            lambda p: p.add_argument(
                "--faults", type=Path, required=True
            ),
            lambda p: p.add_argument(
                "--coverage",
                type=Path,
                default=None,
                help="coverage.csv sidecar (default: next to pairs.csv)",
            ),
            lambda p: p.add_argument(
                "--out", type=Path, default=None, help="write per-bug CSV"
            ),
            lambda p: p.add_argument("--seed", type=int, default=42),
            lambda p: p.add_argument("--bootstrap", type=int, default=2000),
        ],
    )
    add("compare", "Compare model configurations on leave-one-bug-out.", mode_compare, [
        lambda p: p.add_argument("--pairs", type=Path, default=DATA / "pairs.csv"),
        lambda p: p.add_argument("--seed", type=int, default=42),
    ])
    add("run-all", "Full train -> evaluate -> baselines -> timing pipeline.",
        mode_run_all, [
            lambda p: p.add_argument("--rebuild", action="store_true",
                                     help="rebuild the corpus"),
            lambda p: p.add_argument("--skip-benchmark", action="store_true",
                                     help="skip the timing benchmark"),
        ])
    add("localize", "Rank lines for a new buggy program with a saved model.",
        mode_localize, [
            lambda p: p.add_argument("--model", type=Path, default=DEFAULT_MODEL),
            lambda p: p.add_argument("--candidates", type=Path, required=True),
            lambda p: p.add_argument("--baseline-tests", type=Path, required=True),
            lambda p: p.add_argument("--output", type=Path),
        ])
    add("demo", "Run the synthetic smoke demo.", mode_demo)
    test = add("test", "Run the project test suite.", mode_test)
    test.add_argument(
        "pytest_args", nargs=argparse.REMAINDER,
        help="arguments passed through to pytest (e.g. -q)",
    )

    args = parser.parse_args()
    pytest_args = getattr(args, "pytest_args", None)
    if pytest_args and pytest_args[0] == "--":
        args.pytest_args = pytest_args[1:]
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
