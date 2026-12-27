"""Java / Defects4J adapter for the generic corpus builder.

Relies on a selective Defects4J 3.0.1 setup under
``benchmarks/work/_defects4j_framework`` (see ``docs/JAVA_SPIKE.md``):
JDK 11, Major 3.0.1, a bare project repository, and local Perl modules.
Mutants are generated with Major (Defects4J's ``mutation`` target) and
evaluated with Major's Ant JUnit analyzer (``exportKillMap``); per-test source
line coverage is collected with the JaCoCo agent.
"""

from __future__ import annotations

import csv
import difflib
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

from .base import VersionContext

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "benchmarks" / "work"
D4J_ROOT = Path(
    os.environ.get("MLPMT_D4J_ROOT", str(WORK / "_defects4j_framework"))
)
JDK_HOME = Path(
    os.environ.get("MLPMT_JDK11", str(WORK / "_tools" / "jdk-11.0.33.1+1"))
)
PERL5LIB = Path(
    os.environ.get("MLPMT_PERL5LIB", str(WORK / "_tools" / "perl5" / "lib" / "perl5"))
)
TOOLS = WORK / "_tools"
JACOCO_AGENT = TOOLS / "org.jacoco.agent-0.8.12-runtime.jar"
JACOCO_CLI = TOOLS / "org.jacoco.cli-0.8.12-nodeps.jar"
RUNNER_DIR = TOOLS / "java"
D4J_CLI = D4J_ROOT / "framework" / "bin" / "defects4j"
MAJOR_ANT = D4J_ROOT / "major" / "bin" / "ant"
SUBJECT_PARENT = D4J_ROOT / "framework" / "projects"
JAVA_WORK = WORK / "_java"

_TEST_FROM_ALL_RE = re.compile(r"^([^\s(]+?)(?:\[[^\]]*\])?\(([^()]+)\)$")
_TEST_FROM_MAJOR_RE = re.compile(r"^(.+?)\[([^\[\]]+)\]$")

# Mutants kept per fault file (same default as the Python pipeline).
DEFAULT_MAX_MUTANTS = 300
# Passing tests kept per bug (all bug-related failing tests are kept).
DEFAULT_PASSING_CAP = 6


def _stable_seed(*parts: str) -> int:
    digest = hashlib.sha256("::".join(parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _d4j_env() -> dict[str, str]:
    env = os.environ.copy()
    env["JAVA_HOME"] = str(JDK_HOME)
    env["PATH"] = str(JDK_HOME / "bin") + os.pathsep + env.get("PATH", "")
    env["PERL5LIB"] = (
        str(PERL5LIB) + os.pathsep + env.get("PERL5LIB", "")
    ).rstrip(os.pathsep)
    return env


def _run(
    command: list[str],
    *,
    cwd: Path | None = None,
    timeout: int = 900,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        [str(c) for c in command],
        cwd=cwd,
        env=_d4j_env(),
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    if check and completed.returncode != 0:
        raise RuntimeError(
            f"Command failed ({completed.returncode}): {' '.join(map(str, command))}\n"
            f"{completed.stdout[-2000:]}\n{completed.stderr[-2000:]}"
        )
    return completed


def _parse_all_tests(path: Path) -> set[str]:
    if not path.exists():
        return set()
    tests: set[str] = set()
    for raw in path.read_text(errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        match = _TEST_FROM_ALL_RE.match(line)
        if match:
            tests.add(f"{match.group(2)}::{match.group(1)}")
    return tests


def _parse_failing_tests(path: Path) -> set[str]:
    if not path.exists():
        return set()
    failures: set[str] = set()
    for raw in path.read_text(errors="replace").splitlines():
        if not raw.startswith("--- "):
            continue
        name = raw[4:].strip()
        # Defects4J writes class::method; normalize parameterized class names
        # if they ever carry parameters.
        if "::" in name:
            cls, method = name.split("::", 1)
            method = re.sub(r"\[.*\]$", "", method)
            failures.add(f"{cls}::{method}")
        else:
            failures.add(name)
    return failures


def _normalize_major_test_name(name: str) -> str:
    name = name.strip()
    match = _TEST_FROM_MAJOR_RE.match(name)
    if match:
        return f"{match.group(1)}::{match.group(2)}"
    return name


def _java_mutable_lines(source: str) -> set[int]:
    """Line numbers that carry Java code (not blank/comment-only)."""
    lines: set[int] = set()
    in_block = False
    for number, raw in enumerate(source.splitlines(), 1):
        line = raw.strip()
        if in_block:
            if "*/" in line:
                in_block = False
                line = line.split("*/", 1)[1].strip()
            else:
                continue
        if not line:
            continue
        if line.startswith("/*"):
            if "*/" in line:
                line = line.split("*/", 1)[1].strip()
            else:
                in_block = True
                continue
        if not line or line.startswith("//"):
            continue
        if all(char in "{}();,." for char in line):
            continue
        lines.add(number)
    return lines


def fault_lines_between(buggy_text: str, fixed_text: str) -> list[int]:
    """Return the buggy-version line numbers the fix removes/changes.

    Replaces/deletions map to the affected buggy lines; pure insertions in the
    fix map to the following mutable buggy statement (or the preceding one at
    end of file). Blank/comment-only and brace-only lines are ignored.
    """
    buggy_lines = buggy_text.splitlines()
    fixed_lines = fixed_text.splitlines()
    mutable = _java_mutable_lines(buggy_text)
    matcher = difflib.SequenceMatcher(
        None, buggy_lines, fixed_lines, autojunk=False
    )
    lines: list[int] = []
    for tag, i1, i2, _j1, _j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            lines.extend(range(i1 + 1, i2 + 1))
        elif tag == "insert":
            next_line = (
                buggy_lines[i1].strip() if i1 < len(buggy_lines) else ""
            )
            prefer_preceding = not next_line or next_line.startswith("}")
            if prefer_preceding:
                candidate = next(
                    (
                        line
                        for line in range(i1, 0, -1)
                        if line in mutable
                    ),
                    None,
                )
            else:
                candidate = next(
                    (
                        line
                        for line in range(i1 + 1, len(buggy_lines) + 1)
                        if line in mutable
                    ),
                    None,
                )
            if candidate is not None:
                lines.append(candidate)
    return sorted({line for line in lines if line in mutable})


class JavaDefects4JAdapter:
    """Defects4J / Java implementation of the benchmark adapter protocol."""

    name = "java-defects4j"

    def __init__(
        self,
        bugs: list[dict] | None = None,
        *,
        pass_cap: int = DEFAULT_PASSING_CAP,
        max_mutants: int | None = None,
    ) -> None:
        self._bugs = bugs or [{"project": "Lang", "bug": 1}]
        self.pass_cap = pass_cap
        self._max_mutants_override = max_mutants
        self.work_dir = JAVA_WORK

    # -- benchmark metadata -------------------------------------------------
    def bugs(self) -> list[dict]:
        return self._bugs

    def sampling_mode(self) -> str:
        return os.environ.get("MLPMT_SAMPLE_MODE", "stratified_floor")

    def clear_checkpoints(self) -> Path:
        cache = self.work_dir / "_checkpoints" / self.sampling_mode()
        if cache.exists():
            shutil.rmtree(cache)
        return cache

    def max_mutants(self, spec: dict) -> int:
        if self._max_mutants_override is not None:
            return int(self._max_mutants_override)
        return int(spec.get("max_mutants", DEFAULT_MAX_MUTANTS))

    def _project(self, spec: dict) -> str:
        return str(spec["project"])

    def _bug(self, spec: dict) -> int:
        return int(spec["bug"])

    def _bug_key(self, spec: dict) -> str:
        return f"{self._project(spec)}-{self._bug(spec)}"

    def bug_dir(self, spec: dict) -> Path:
        return SUBJECT_PARENT / self._project(spec)

    def checkout_path(self, spec: dict, is_fixed: bool) -> Path:
        suffix = "_fixed" if is_fixed else ""
        return (
            self.work_dir
            / "checkouts"
            / f"{self._project(spec)}_{self._bug(spec)}{suffix}"
        )

    def version_name(self, spec: dict, is_fixed: bool) -> str:
        return self._bug_key(spec) + ("-fixed" if is_fixed else "")

    def task_name(self, spec: dict, is_fixed: bool, task_index: int) -> str:
        return (
            f"{self._bug_key(spec)}_{'f' if is_fixed else 'b'}_{task_index}"
        )

    def checkpoint_path(
        self, spec: dict, is_fixed: bool, task_index: int
    ) -> Path:
        return (
            self.work_dir
            / "_checkpoints"
            / self.sampling_mode()
            / f"{self.task_name(spec, is_fixed, task_index)}.pkl"
        )

    # -- checkout / compile / sandboxes ------------------------------------
    def _ensure_checkout(self, spec: dict, is_fixed: bool) -> Path:
        target = self.checkout_path(spec, is_fixed)
        marker = target / ".mlpmt_compiled"
        if not (target / ".defects4j.config").exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.rmtree(target)
            version = f"{self._bug(spec)}{'f' if is_fixed else 'b'}"
            _run(
                [
                    "perl",
                    D4J_CLI,
                    "checkout",
                    "-p",
                    self._project(spec),
                    "-v",
                    version,
                    "-w",
                    target,
                ],
                cwd=D4J_ROOT,
                check=True,
            )
        if not marker.exists():
            _run(
                ["perl", D4J_CLI, "compile", "-w", target],
                cwd=D4J_ROOT,
                check=True,
            )
            marker.write_text("compiled\n")
        return target

    def _copy_sandbox(self, source: Path, name: str) -> Path:
        target = self.work_dir / "sandboxes" / name
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        ignore = shutil.ignore_patterns(
            ".git",
            ".classes_mutated",
            ".classes_instrumented",
            ".classes_tmp",
            "mutants.log",
            ".mutation.log",
            "coverage.xml",
            "cobertura.ser",
            "failing_tests",
            "all_tests",
            "mlpmt_*",
            "*.exec",
        )
        shutil.copytree(source, target, ignore=ignore, symlinks=True)
        return target

    def make_version_sandbox(
        self, spec: dict, is_fixed: bool, task_index: int
    ) -> Path:
        source = self._ensure_checkout(spec, is_fixed)
        return self._copy_sandbox(
            source, self.task_name(spec, is_fixed, task_index)
        )

    def prepare_selection(self, spec: dict) -> tuple[Path, Path]:
        buggy = self._ensure_checkout(spec, False)
        fixed = self._ensure_checkout(spec, True)
        key = self._bug_key(spec)
        return (
            self._copy_sandbox(buggy, f"{key}_select"),
            self._copy_sandbox(fixed, f"{key}_select_fixed"),
        )

    # -- tests / baseline ---------------------------------------------------
    def _run_relevant_tests(self, sandbox: Path) -> tuple[set[str], set[str]]:
        for name in ("all_tests", "failing_tests"):
            (sandbox / name).unlink(missing_ok=True)
        _run(["perl", D4J_CLI, "test", "-r", "-w", sandbox], cwd=D4J_ROOT)
        all_tests = _parse_all_tests(sandbox / "all_tests")
        failing = _parse_failing_tests(sandbox / "failing_tests")
        return all_tests, failing

    def _run_single_test(self, sandbox: Path, test_id: str, cp: str | None = None) -> str:
        if cp is None:
            cp = self._export_property(sandbox, "cp.test")
        completed = _run(
            [
                JDK_HOME / "bin" / "java",
                "-cp",
                f"{RUNNER_DIR}{os.pathsep}{cp}",
                "PerTestRunner",
                test_id,
            ],
            timeout=300,
        )
        return "pass" if completed.returncode == 0 else "fail"

    def select_tests(
        self,
        spec: dict,
        sandbox: Path,
        fixed_sandbox: Path,
    ) -> tuple[list[str], list[str]]:
        buggy_all, buggy_fail = self._run_relevant_tests(sandbox)
        fixed_all, fixed_fail = self._run_relevant_tests(fixed_sandbox)
        if not buggy_all:
            raise RuntimeError(f"No tests collected for {self._bug_key(spec)}")
        fixed_pass = fixed_all - fixed_fail
        failing = sorted(
            t for t in buggy_fail if t in buggy_all and t in fixed_pass
        )
        if not failing:
            raise RuntimeError(
                f"No bug-related failing test on {self._bug_key(spec)}"
            )
        # Prefer passing tests from the same test classes as the failing
        # (trigger) tests: tests from unrelated relevant classes often do not
        # execute the mutated class at all, which wastes the passing budget.
        failing_classes = {t.split("::", 1)[0] for t in failing}
        passing = sorted(
            t for t in (buggy_all - buggy_fail) if t in fixed_pass
        )
        same_class = [
            t for t in passing if t.split("::", 1)[0] in failing_classes
        ]
        other = [t for t in passing if t.split("::", 1)[0] not in failing_classes]
        rng = random.Random(_stable_seed("passing", self._bug_key(spec)))
        chosen = rng.sample(same_class, min(self.pass_cap, len(same_class)))
        if len(chosen) < self.pass_cap:
            remaining = self.pass_cap - len(chosen)
            chosen.extend(rng.sample(other, min(remaining, len(other))))
        return failing + chosen, failing

    def fault_lines(
        self, spec: dict, checkout: Path
    ) -> dict[str, list[int]]:
        """Map fix-touched files to buggy-version fault line numbers.

        Defects4J's ``src.patch`` is the reverse diff (fixed -> buggy): checkout
        derives the buggy version by applying it to the fixed revision. We
        therefore diff the two checked-out files directly (buggy -> fixed) so
        fault lines always refer to the buggy revision. Pure insertions in the
        fix mark the following mutable buggy statement.
        """
        patch = (
            self.bug_dir(spec)
            / "patches"
            / f"{self._bug(spec)}.src.patch"
        ).read_text()
        touched = re.findall(
            r"^diff --git a/(\S+) b/(\S+)", patch, flags=re.MULTILINE
        )
        fixed_checkout = self._ensure_checkout(spec, True)
        result: dict[str, list[int]] = {}
        for buggy_path, fixed_path in touched:
            relative = fixed_path or buggy_path
            buggy_file = checkout / relative
            fixed_file = fixed_checkout / relative
            if not buggy_file.exists() or not fixed_file.exists():
                continue
            kept = fault_lines_between(
                buggy_file.read_text(encoding="utf-8", errors="replace"),
                fixed_file.read_text(encoding="utf-8", errors="replace"),
            )
            if kept:
                result[relative] = kept
        return result

    def baseline(
        self, sandbox: Path, spec: dict, tests: list[str]
    ) -> dict[str, str]:
        try:
            all_tests, failing = self._run_relevant_tests(sandbox)
        except Exception:  # noqa: BLE001 - fall back to per-test runner
            all_tests, failing = set(), set()
        if not all_tests and not failing:
            result: dict[str, str] = {}
            for test_id in tests:
                result[test_id] = self._run_single_test(sandbox, test_id)
            return result
        result = {}
        for test_id in tests:
            if test_id in failing:
                result[test_id] = "fail"
            elif test_id in all_tests:
                result[test_id] = "pass"
            else:
                result[test_id] = self._run_single_test(sandbox, test_id)
        return result

    # -- Defects4J property export -----------------------------------------
    def _export_property(self, sandbox: Path, prop: str) -> str:
        completed = _run(
            ["perl", D4J_CLI, "export", "-p", prop, "-w", sandbox],
            cwd=D4J_ROOT,
            check=True,
        )
        lines = [
            line.strip()
            for line in completed.stdout.splitlines()
            if line.strip()
        ]
        return lines[-1] if lines else ""

    # -- per-test coverage (JaCoCo) ----------------------------------------
    def _per_test_coverage(
        self, context: VersionContext
    ) -> dict[str, dict[str, set[int]]]:
        cache_path = context.sandbox / "mlpmt_coverage.json"
        if cache_path.exists():
            raw = json.loads(cache_path.read_text())
            return {
                test: {
                    file: set(lines) for file, lines in files.items()
                }
                for test, files in raw.items()
            }

        sandbox = context.sandbox
        cp_test = self._export_property(sandbox, "cp.test")
        src_dir = self._export_property(sandbox, "dir.src.classes")
        entries = [e for e in cp_test.split(os.pathsep) if e]
        classfiles = next(
            (e for e in entries if e.endswith("/classes")),
            str(sandbox / "target" / "classes"),
        )
        work_dir = sandbox / ".mlpmt_jacoco"
        work_dir.mkdir(parents=True, exist_ok=True)
        coverage: dict[str, dict[str, set[int]]] = {}
        for index, test_id in enumerate(context.tests):
            exec_file = work_dir / f"{index}.exec"
            xml_file = work_dir / f"{index}.xml"
            for stale in (exec_file, xml_file):
                stale.unlink(missing_ok=True)
            _run(
                [
                    JDK_HOME / "bin" / "java",
                    f"-javaagent:{JACOCO_AGENT}=destfile={exec_file}",
                    "-cp",
                    f"{RUNNER_DIR}{os.pathsep}{cp_test}",
                    "PerTestRunner",
                    test_id,
                ],
                timeout=300,
            )
            if not exec_file.exists():
                coverage[test_id] = {}
                continue
            _run(
                [
                    JDK_HOME / "bin" / "java",
                    "-jar",
                    JACOCO_CLI,
                    "report",
                    exec_file,
                    "--classfiles",
                    classfiles,
                    "--sourcefiles",
                    str(sandbox / src_dir),
                    "--xml",
                    xml_file,
                ],
                timeout=300,
            )
            coverage[test_id] = (
                self._parse_jacoco_xml(xml_file, src_dir)
                if xml_file.exists()
                else {}
            )
        cache_path.write_text(
            json.dumps(
                {
                    test: {
                        file: sorted(lines) for file, lines in files.items()
                    }
                    for test, files in coverage.items()
                }
            )
        )
        return coverage

    @staticmethod
    def _parse_jacoco_xml(
        xml_file: Path, src_dir: str
    ) -> dict[str, set[int]]:
        root = ET.parse(xml_file).getroot()
        result: dict[str, set[int]] = {}
        for package in root.findall("package"):
            package_name = package.attrib.get("name", "")
            for sourcefile in package.findall("sourcefile"):
                name = sourcefile.attrib.get("name", "")
                rel = "/".join(
                    part for part in (src_dir, package_name, name) if part
                )
                lines = {
                    int(line.attrib["nr"])
                    for line in sourcefile.findall("line")
                    if int(line.attrib.get("ci", "0")) > 0
                    or int(line.attrib.get("cb", "0")) > 0
                }
                if lines:
                    result[rel] = lines
        return result

    # -- mutants (Major) ----------------------------------------------------
    def _parse_mutants_log(self, log_path: Path) -> list[dict]:
        mutants: list[dict] = []
        for raw in log_path.read_text(errors="replace").splitlines():
            line = raw.strip()
            if not line:
                continue
            fields = line.split(":", 7)
            if len(fields) < 8:
                continue
            mutant_no = int(fields[0])
            op = fields[1]
            orig = fields[2]
            repl = fields[3]
            target = fields[4]
            line_number = int(fields[5])
            detail = fields[7]
            class_name = target.split("@", 1)[0]
            mutants.append(
                {
                    "mutant_no": mutant_no,
                    "mutation_type": op,
                    "mutated_operator": orig,
                    "replacement_operator": repl,
                    "class_name": class_name,
                    "line_number": line_number,
                    "detail": detail,
                }
            )
        return mutants

    def _class_to_file(
        self, class_name: str, src_dir: str
    ) -> str:
        outer = class_name.split("$", 1)[0]
        return f"{src_dir}/{outer.replace('.', '/')}.java"

    def _ensure_mutants(self, context: VersionContext) -> None:
        sandbox = context.sandbox
        log = sandbox / "mutants.log"
        mutated = sandbox / ".classes_mutated"
        if log.exists() and mutated.exists():
            return
        passing = [
            t
            for t in context.tests
            if context.baseline_results.get(t) == "pass"
        ]
        target = passing[0] if passing else context.tests[0]
        _run(
            [
                "perl",
                D4J_CLI,
                "mutation",
                "-w",
                sandbox,
                "-t",
                target,
            ],
            cwd=D4J_ROOT,
            timeout=1800,
        )
        if not (log.exists() and mutated.exists()):
            raise RuntimeError(
                f"Major did not generate mutants for {context.version_name}"
            )

    def _select_mutants(
        self,
        mutants: list[dict],
        version_name: str,
        relative_file: str,
        max_mutants: int,
    ) -> list[dict]:
        if len(mutants) <= max_mutants:
            return mutants
        mode = self.sampling_mode()
        rng = random.Random(_stable_seed(version_name, relative_file))
        if mode == "uniform":
            shuffled = list(mutants)
            rng.shuffle(shuffled)
            return shuffled[:max_mutants]
        by_line: dict[int, list[dict]] = {}
        for mutant in mutants:
            by_line.setdefault(mutant["line_number"], []).append(mutant)
        lines = sorted(by_line)
        rng.shuffle(lines)
        selected: list[dict] = []
        depth = 0
        while len(selected) < max_mutants:
            added = False
            for line in lines:
                candidates = by_line[line]
                if depth < len(candidates):
                    selected.append(candidates[depth])
                    added = True
                    if len(selected) >= max_mutants:
                        break
            if not added:
                break
            depth += 1
        return selected

    def _write_mutation_build(
        self,
        sandbox: Path,
        tests: list[str],
        mutant_numbers: list[int],
    ) -> Path:
        cp_test = self._export_property(sandbox, "cp.test")
        entries = [e for e in cp_test.split(os.pathsep) if e]
        include_file = sandbox / "mlpmt_mutants.txt"
        include_file.write_text(
            "\n".join(str(number) for number in mutant_numbers) + "\n"
        )
        classpath_xml = "\n".join(
            f'    <pathelement location="{escape(entry)}"/>'
            for entry in [str(sandbox / ".classes_mutated"), *entries]
        )
        by_class: dict[str, list[str]] = {}
        for test_id in tests:
            if "::" not in test_id:
                continue
            cls, method = test_id.split("::", 1)
            by_class.setdefault(cls, []).append(method)
        test_xml = "\n".join(
            f'      <test name="{escape(cls)}" methods="{escape(",".join(methods))}"/>'
            for cls, methods in sorted(by_class.items())
        )
        xml = f"""<project name="mlpmt-mutation" default="mutation.test">
  <target name="mutation.test">
    <junit printsummary="false" showoutput="false" fork="no"
           mutationAnalysis="true"
           exportKillMap="true"
           killMapFile="mlpmt_killMap.csv"
           testOrder="sort_methods"
           haltonfailure="false"
           excludeFailingTests="false"
           timeoutFactor="16"
           includeMutantsFile="mlpmt_mutants.txt"
           mutantDetailsFile="mlpmt_kill_details.csv"
           summaryFile="mlpmt_summary.csv"
           covMapFile="mlpmt_covMap.csv"
           testMapFile="mlpmt_testMap.csv">
      <classpath>
{classpath_xml}
      </classpath>
{test_xml}
    </junit>
  </target>
</project>
"""
        for name in (
            "mlpmt_killMap.csv",
            "mlpmt_covMap.csv",
            "mlpmt_testMap.csv",
            "mlpmt_kill_details.csv",
            "mlpmt_summary.csv",
        ):
            (sandbox / name).unlink(missing_ok=True)
        build_file = sandbox / "mlpmt_mutation.xml"
        build_file.write_text(xml)
        return build_file

    def _read_major_matrix(
        self, sandbox: Path
    ) -> tuple[dict[int, str], set[tuple[int, int]], set[tuple[int, int]]]:
        test_no_to_name: dict[int, str] = {}
        test_map = sandbox / "mlpmt_testMap.csv"
        if test_map.exists():
            for row in csv.DictReader(test_map.open()):
                try:
                    test_no = int(row["TestNo"])
                except (KeyError, ValueError):
                    continue
                test_no_to_name[test_no] = _normalize_major_test_name(
                    row.get("TestName", "")
                )
        killed: set[tuple[int, int]] = set()
        kill_map = sandbox / "mlpmt_killMap.csv"
        if kill_map.exists():
            for row in csv.DictReader(kill_map.open()):
                try:
                    killed.add((int(row["TestNo"]), int(row["MutantNo"])))
                except (KeyError, ValueError):
                    continue
        covered: set[tuple[int, int]] = set()
        cov_map = sandbox / "mlpmt_covMap.csv"
        if cov_map.exists():
            for row in csv.DictReader(cov_map.open()):
                try:
                    covered.add((int(row["TestNo"]), int(row["MutantNo"])))
                except (KeyError, ValueError):
                    continue
        return test_no_to_name, covered, killed

    def run_mutants(
        self,
        context: VersionContext,
        relative_file: str,
        max_mutants: int,
    ) -> tuple[list[dict], int, int]:
        self._ensure_mutants(context)
        src_dir = self._export_property(context.sandbox, "dir.src.classes")
        all_mutants = self._parse_mutants_log(context.sandbox / "mutants.log")
        file_mutants = [
            mutant
            for mutant in all_mutants
            if self._class_to_file(mutant["class_name"], src_dir)
            == relative_file
        ]
        if not file_mutants:
            return [], 0, 0
        selected_mutants = self._select_mutants(
            file_mutants,
            context.version_name,
            relative_file,
            max_mutants,
        )
        build_file = self._write_mutation_build(
            context.sandbox,
            context.tests,
            [m["mutant_no"] for m in selected_mutants],
        )
        _run(
            [MAJOR_ANT, "-f", build_file],
            cwd=context.sandbox,
            timeout=1800,
            check=True,
        )
        test_no_to_name, covered, killed = self._read_major_matrix(
            context.sandbox
        )
        test_id_to_no = {
            name: number for number, name in test_no_to_name.items()
        }
        coverage = self._per_test_coverage(context)

        rows: list[dict] = []
        for mutant in selected_mutants:
            mutant_no = mutant["mutant_no"]
            for test_id in context.tests:
                test_no = test_id_to_no.get(test_id)
                baseline_result = context.baseline_results.get(
                    test_id, "fail"
                )
                if test_no is None:
                    mutant_result = baseline_result
                    mutant_covered = False
                else:
                    pair = (test_no, mutant_no)
                    if pair in killed:
                        mutant_result = "fail"
                        mutant_covered = True
                    elif pair in covered:
                        mutant_result = "pass"
                        mutant_covered = True
                    else:
                        mutant_result = baseline_result
                        mutant_covered = False
                line_covered = mutant["line_number"] in coverage.get(
                    test_id, {}
                ).get(relative_file, set())
                rows.append(
                    {
                        "source_version": context.version_name,
                        "mutant_id": (
                            f"{context.version_name}::{relative_file}::"
                            f"{mutant_no}"
                        ),
                        "line_number": mutant["line_number"],
                        "file": relative_file,
                        "test_id": test_id,
                        "mutation_type": mutant["mutation_type"],
                        "mutated_operator": mutant["mutated_operator"],
                        "replacement_operator": mutant["replacement_operator"],
                        "ast_depth": 0,
                        "parent_node_type": "Unknown",
                        "test_covers_mutation": int(
                            line_covered or mutant_covered
                        ),
                        "baseline_test_result": baseline_result,
                        "outcome_changed": int(
                            mutant_result != baseline_result
                        ),
                    }
                )
        return rows, 0, 0
