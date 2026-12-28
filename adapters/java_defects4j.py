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
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd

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
JAVAPARSER_JAR = TOOLS / "javaparser-core.jar"
RUNNER_DIR = TOOLS / "java"
JAVA_TOOLS_SRC = Path(__file__).resolve().parent / "java_tools"
JUNIT_JAR = D4J_ROOT / "framework" / "projects" / "lib" / "junit-4.12-hamcrest-1.3.jar"
D4J_CLI = D4J_ROOT / "framework" / "bin" / "defects4j"
MAJOR_ANT = D4J_ROOT / "major" / "bin" / "ant"
SUBJECT_PARENT = D4J_ROOT / "framework" / "projects"
JAVA_WORK = WORK / "_java"

_TOOL_URLS = {
    JACOCO_AGENT: "https://repo1.maven.org/maven2/org/jacoco/org.jacoco.agent/0.8.12/org.jacoco.agent-0.8.12-runtime.jar",
    JACOCO_CLI: "https://repo1.maven.org/maven2/org/jacoco/org.jacoco.cli/0.8.12/org.jacoco.cli-0.8.12-nodeps.jar",
    JAVAPARSER_JAR: "https://repo1.maven.org/maven2/com/github/javaparser/javaparser-core/3.25.10/javaparser-core-3.25.10.jar",
}

# Defects4J project name -> (bare repo name, upstream git URL).
_PROJECT_REPOS = {
    "Lang": ("commons-lang", "https://github.com/apache/commons-lang.git"),
    "Csv": ("commons-csv", "https://github.com/apache/commons-csv.git"),
    "Codec": ("commons-codec", "https://github.com/apache/commons-codec.git"),
    "Compress": ("commons-compress", "https://github.com/apache/commons-compress.git"),
    "Math": ("commons-math", "https://github.com/apache/commons-math.git"),
    "Cli": ("commons-cli", "https://github.com/apache/commons-cli.git"),
    "Collections": ("commons-collections", "https://github.com/apache/commons-collections.git"),
    "JxPath": ("commons-jxpath", "https://github.com/apache/commons-jxpath.git"),
    "Gson": ("gson", "https://github.com/google/gson.git"),
    "JacksonCore": ("jackson-core", "https://github.com/FasterXML/jackson-core.git"),
    "JacksonDatabind": ("jackson-databind", "https://github.com/FasterXML/jackson-databind.git"),
    "JacksonXml": ("jackson-dataformat-xml", "https://github.com/FasterXML/jackson-dataformat-xml.git"),
    "Jsoup": ("jsoup", "https://github.com/jhy/jsoup.git"),
    "Mockito": ("mockito", "https://github.com/mockito/mockito.git"),
    "Time": ("joda-time", "https://github.com/JodaOrg/joda-time.git"),
    "Closure": ("closure-compiler", "https://github.com/google/closure-compiler.git"),
}

_TEST_FROM_ALL_RE = re.compile(r"^([^\s(]+?)(?:\[[^\]]*\])?\(([^()]+)\)$")
_TEST_FROM_MAJOR_RE = re.compile(r"^([^\[\s]+)\[(.+)\]$")
_STABILITY_MAX_ATTEMPTS = 3
_TOOLS_READY = False
_TEMPLATE_READY = False

DEFAULT_MAJOR_OPS = ["AOR", "LOR", "SOR", "COR", "ROR", "ORU", "LVR", "STD"]
BROAD_MAJOR_OPS = DEFAULT_MAJOR_OPS + ["EVR"]
_TEMPLATE_REPLACEMENTS = (
    ("//DEL(RETURN);", "DEL(RETURN);"),
    ("//DEL(CONT);", "DEL(CONT);"),
    ("//DEL(BREAK);", "DEL(BREAK);"),
    ("//LIT(STRING);", "LIT(STRING);"),
)


def _broad_mutation_enabled() -> bool:
    return os.environ.get("MLPMT_JAVA_BROAD_MUTATION", "1") != "0"


def _ensure_major_template() -> None:
    """Enable broader Major operators once (string literals, return/break/continue deletions)."""
    global _TEMPLATE_READY
    if _TEMPLATE_READY or not _broad_mutation_enabled():
        return
    template = D4J_ROOT / "framework" / "util" / "template.mml"
    if template.exists():
        text = template.read_text()
        updated = text
        for old, new in _TEMPLATE_REPLACEMENTS:
            updated = updated.replace(old, new)
        if updated != text:
            tmp = template.with_suffix(".mml.tmp")
            tmp.write_text(updated)
            tmp.replace(template)
    _TEMPLATE_READY = True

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


def _ensure_java_tools() -> None:
    """Download/compile the small Java helper toolchain on first use."""
    global _TOOLS_READY
    if _TOOLS_READY:
        return
    RUNNER_DIR.mkdir(parents=True, exist_ok=True)
    for path, url in _TOOL_URLS.items():
        if path.exists() and path.stat().st_size > 0:
            continue
        print(f"[java-tools] downloading {path.name} ...", flush=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(path)
    tools = [
        ("PerTestRunner", JUNIT_JAR),
        ("AstFeatures", JAVAPARSER_JAR),
    ]
    for class_name, classpath in tools:
        source = JAVA_TOOLS_SRC / f"{class_name}.java"
        target = RUNNER_DIR / f"{class_name}.class"
        if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
            continue
        command = [
            JDK_HOME / "bin" / "javac",
            "-d",
            RUNNER_DIR,
            "-cp",
            str(classpath),
            str(source),
        ]
        _run(command, check=True)
    _TOOLS_READY = True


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
        cls = match.group(1)
        method = re.sub(r"\[.*\]$", "", match.group(2))
        return f"{cls}::{method}"
    return name


def _stable_sets(
    attempts: list[tuple[set[str], set[str]]],
) -> tuple[set[str], set[str]]:
    """Vote across runs for flaky-free (all_tests, failing_tests) sets."""
    all_tests: set[str] = set().union(*(a for a, _ in attempts))
    failing: set[str] = set()
    for test_id in all_tests:
        fail_votes = sum(1 for _, f in attempts if test_id in f)
        pass_votes = sum(1 for a, _ in attempts if test_id in a and test_id not in f)
        if fail_votes >= 2 or (fail_votes > pass_votes and len(attempts) < 2):
            failing.add(test_id)
    return all_tests, failing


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
    def _ensure_repo(self, project: str) -> Path:
        if project not in _PROJECT_REPOS:
            raise RuntimeError(
                f"No git mirror mapping for Defects4J project {project!r}; "
                "add it to adapters.java_defects4j._PROJECT_REPOS"
            )
        repo_name, url = _PROJECT_REPOS[project]
        repo = D4J_ROOT / "project_repos" / f"{repo_name}.git"
        if repo.exists():
            return repo
        print(f"[java-repo] cloning {repo_name} from {url} ...", flush=True)
        repo.parent.mkdir(parents=True, exist_ok=True)
        tmp = repo.with_name(repo.name + ".tmp")
        if tmp.exists():
            shutil.rmtree(tmp)
        _run(
            ["git", "clone", "--mirror", url, tmp],
            timeout=1200,
            check=True,
        )
        tmp.replace(repo)
        return repo

    def _ensure_checkout(self, spec: dict, is_fixed: bool) -> Path:
        target = self.checkout_path(spec, is_fixed)
        marker = target / ".mlpmt_compiled"
        if not (target / ".defects4j.config").exists():
            self._ensure_repo(self._project(spec))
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

    @staticmethod
    def _directory_size(path: Path) -> int:
        total = 0
        for root, _dirs, files in os.walk(path):
            for name in files:
                try:
                    total += (Path(root) / name).stat().st_size
                except OSError:
                    pass
        return total

    def cleanup_temp_workspace(self) -> int:
        """Delete disposable sandboxes/checkouts, keeping checkpoints/coverage cache."""
        freed = 0
        for name in ("sandboxes", "checkouts"):
            path = self.work_dir / name
            if not path.exists():
                continue
            freed += self._directory_size(path)
            shutil.rmtree(path)
        if freed:
            print(
                f"[cleanup] Removed disposable Java sandboxes/checkouts "
                f"({freed / (1024 ** 3):.2f} GB freed); kept checkpoints, "
                f"coverage cache, and corpus outputs.",
                flush=True,
            )
        return freed

    def prepare_selection(self, spec: dict) -> tuple[Path, Path]:
        _ensure_java_tools()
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

    def _stable_relevant_tests(
        self, sandbox: Path
    ) -> tuple[set[str], set[str]]:
        """Run relevant tests until two runs agree (vote if flaky)."""
        attempts: list[tuple[set[str], set[str]]] = []
        for _ in range(_STABILITY_MAX_ATTEMPTS):
            attempts.append(self._run_relevant_tests(sandbox))
            if len(attempts) >= 2 and attempts[-1] == attempts[-2]:
                return attempts[-1]
        return _stable_sets(attempts)

    def _run_single_test(self, sandbox: Path, test_id: str, cp: str | None = None) -> str:
        _ensure_java_tools()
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
        buggy_all, buggy_fail = self._stable_relevant_tests(sandbox)
        fixed_all, fixed_fail = self._stable_relevant_tests(fixed_sandbox)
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
            all_tests, failing = self._stable_relevant_tests(sandbox)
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
    @staticmethod
    def _classfiles_dir(sandbox: Path, cp_test: str, src_dir: str) -> str:
        """Locate the compiled main-classes directory from ``cp.test``."""
        entries = [e for e in cp_test.split(os.pathsep) if e]
        for entry in entries:
            if entry.endswith("/classes"):
                return entry
        for entry in entries:
            path = Path(entry)
            if not path.is_dir():
                continue
            if "/tests" in entry or "/test-classes" in entry:
                continue
            if src_dir and str(path).startswith(str(sandbox / src_dir)):
                continue
            if any(path.rglob("*.class")):
                return entry
        fallback = sandbox / "target" / "classes"
        return str(fallback)

    def _coverage_cache_path(self, spec: dict, is_fixed: bool) -> Path:
        return (
            self.work_dir
            / "_coverage_cache"
            / f"{self._bug_key(spec)}_{'f' if is_fixed else 'b'}.json"
        )

    def _per_test_coverage(
        self, context: VersionContext
    ) -> dict[str, dict[str, set[int]]]:
        _ensure_java_tools()
        cache_path = context.sandbox / "mlpmt_coverage.json"
        shared_cache = self._coverage_cache_path(
            context.spec, context.is_fixed
        )
        for path in (cache_path, shared_cache):
            if not path.exists():
                continue
            try:
                raw = json.loads(path.read_text())
            except (json.JSONDecodeError, OSError):
                continue
            if raw and set(raw.keys()) == set(context.tests):
                if path != shared_cache and not shared_cache.exists():
                    shared_cache.parent.mkdir(parents=True, exist_ok=True)
                    shared_cache.write_text(path.read_text())
                return {
                    test: {
                        file: set(lines) for file, lines in files.items()
                    }
                    for test, files in raw.items()
                }

        sandbox = context.sandbox
        cp_test = self._export_property(sandbox, "cp.test")
        src_dir = self._export_property(sandbox, "dir.src.classes")
        classfiles = self._classfiles_dir(sandbox, cp_test, src_dir)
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
        serialized = json.dumps(
            {
                test: {
                    file: sorted(lines) for file, lines in files.items()
                }
                for test, files in coverage.items()
            }
        )
        cache_path.write_text(serialized)
        shared_cache.parent.mkdir(parents=True, exist_ok=True)
        shared_cache.write_text(serialized)
        return coverage

    def write_coverage_sidecar(self, out_dir: Path, tasks: list[tuple]) -> Path | None:
        """Write ``coverage.csv`` (per-version, per-test covered lines)."""
        rows: list[dict] = []
        for spec, _tests, is_fixed, task_index in tasks:
            version_name = self.version_name(spec, is_fixed)
            cache = self._coverage_cache_path(spec, is_fixed)
            if not cache.exists():
                sandbox_cache = (
                    self.work_dir
                    / "sandboxes"
                    / self.task_name(spec, is_fixed, task_index)
                    / "mlpmt_coverage.json"
                )
                if not sandbox_cache.exists():
                    continue
                cache.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(sandbox_cache, cache)
            try:
                raw = json.loads(cache.read_text())
            except (json.JSONDecodeError, OSError):
                continue
            for test_id, files in raw.items():
                for file, lines in files.items():
                    for line in lines:
                        rows.append(
                            {
                                "source_version": version_name,
                                "test_id": test_id,
                                "file": file,
                                "line_number": int(line),
                            }
                        )
        if not rows:
            return None
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "coverage.csv"
        pd.DataFrame(rows).to_csv(path, index=False)
        print(
            f"[corpus] Wrote {len(rows)} per-test coverage rows -> {path}",
            flush=True,
        )
        return path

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
            try:
                offset = int(fields[6])
            except ValueError:
                offset = 0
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
                    "offset": offset,
                    "detail": detail,
                }
            )
        return mutants

    def _ast_metadata(
        self,
        context: VersionContext,
        relative_file: str,
        mutants: list[dict],
    ) -> dict[int, tuple[int, str]]:
        """Compute ast_depth / parent_node_type for mutant positions."""
        _ensure_java_tools()
        source = context.sandbox / relative_file
        if not source.exists():
            return {}
        lines = source.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines(keepends=True)
        starts: list[int] = []
        total = 0
        for line in lines:
            starts.append(total)
            total += len(line)
        positions: list[tuple[int, int, int]] = []
        for mutant in mutants:
            line_no = int(mutant["line_number"])
            offset = int(mutant.get("offset", 0))
            if 1 <= line_no <= len(lines):
                start = starts[line_no - 1]
                col0 = offset - start
                line_length = max(1, len(lines[line_no - 1].rstrip("\r\n")))
                if not (0 <= col0 < line_length):
                    col0 = len(lines[line_no - 1]) - len(
                        lines[line_no - 1].lstrip()
                    )
                col = max(1, col0 + 1)
            else:
                col = 1
            positions.append((int(mutant["mutant_no"]), line_no, col))
        positions_file = context.sandbox / "mlpmt_positions.txt"
        positions_file.write_text(
            "\n".join(f"{mid}\t{line}\t{col}" for mid, line, col in positions)
            + "\n"
        )
        completed = _run(
            [
                JDK_HOME / "bin" / "java",
                "-cp",
                f"{RUNNER_DIR}{os.pathsep}{JAVAPARSER_JAR}",
                "AstFeatures",
                source,
                positions_file,
            ],
            timeout=300,
        )
        metadata: dict[int, tuple[int, str]] = {}
        for raw in completed.stdout.splitlines():
            parts = raw.strip().split(",", 2)
            if len(parts) != 3:
                continue
            try:
                metadata[int(parts[0])] = (int(parts[1]), parts[2])
            except ValueError:
                continue
        return metadata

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
        _ensure_major_template()
        passing = [
            t
            for t in context.tests
            if context.baseline_results.get(t) == "pass"
        ]
        target = passing[0] if passing else context.tests[0]
        ops = (
            BROAD_MAJOR_OPS
            if _broad_mutation_enabled()
            else DEFAULT_MAJOR_OPS
        )
        ops_file = sandbox / "mlpmt_ops.txt"
        ops_file.write_text(" ".join(ops) + "\n")
        _run(
            [
                "perl",
                D4J_CLI,
                "mutation",
                "-w",
                sandbox,
                "-t",
                target,
                "-m",
                ops_file,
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
        for line in lines:
            rng.shuffle(by_line[line])
        # Line floor: every candidate line gets at least one mutant (even when
        # the number of lines exceeds the budget), then deepen round-robin up
        # to max_mutants. This prevents large files from silently dropping
        # whole lines (and potentially the fault line) from the corpus.
        selected = [by_line[line][0] for line in lines if by_line[line]]
        depth = 1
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
        by_class: dict[str, list[str] | None] = {}
        for test_id in tests:
            if "::" not in test_id:
                by_class[test_id.strip()] = None
                continue
            cls, method = test_id.split("::", 1)
            if cls in by_class and by_class[cls] is None:
                continue
            methods = by_class.setdefault(cls, [])
            if methods is not None and method not in methods:
                methods.append(method)
        test_lines = []
        for cls, methods in sorted(by_class.items()):
            if methods is None:
                test_lines.append(f'      <test name="{escape(cls)}"/>')
            else:
                test_lines.append(
                    f'      <test name="{escape(cls)}" '
                    f'methods="{escape(",".join(methods))}"/>'
                )
        test_xml = "\n".join(test_lines)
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

    def _run_major_stable(
        self, sandbox: Path, build_file: Path
    ) -> tuple[dict[int, str], set[tuple[int, int]], set[tuple[int, int]], int]:
        """Run the Major matrix until two runs agree (majority if flaky)."""
        outputs = (
            "mlpmt_killMap.csv",
            "mlpmt_covMap.csv",
            "mlpmt_testMap.csv",
            "mlpmt_kill_details.csv",
            "mlpmt_summary.csv",
        )
        attempts: list[
            tuple[dict[int, str], set[tuple[int, int]], set[tuple[int, int]]]
        ] = []
        for _ in range(_STABILITY_MAX_ATTEMPTS):
            for name in outputs:
                (sandbox / name).unlink(missing_ok=True)
            _run(
                [MAJOR_ANT, "-f", build_file],
                cwd=sandbox,
                timeout=1800,
                check=True,
            )
            attempts.append(self._read_major_matrix(sandbox))
            if len(attempts) >= 2 and attempts[-1] == attempts[-2]:
                return attempts[-1][0], attempts[-1][1], attempts[-1][2], 0
        test_no_to_name = attempts[-1][0]
        cov_sets = [attempt[1] for attempt in attempts]
        kill_sets = [attempt[2] for attempt in attempts]
        all_cov = set().union(*cov_sets)
        stable_cov: set[tuple[int, int]] = set()
        stable_kill: set[tuple[int, int]] = set()
        flaky_cells = 0
        for pair in all_cov:
            cov_votes = sum(pair in s for s in cov_sets)
            if cov_votes < 2:
                flaky_cells += 1
                continue
            stable_cov.add(pair)
            kill_votes = sum(pair in s for s in kill_sets)
            if kill_votes >= 2:
                stable_kill.add(pair)
            elif kill_votes > 0:
                flaky_cells += 1
        return test_no_to_name, stable_cov, stable_kill, flaky_cells

    def run_mutants(
        self,
        context: VersionContext,
        relative_file: str,
        max_mutants: int,
    ) -> tuple[list[dict], int, int]:
        _ensure_java_tools()
        self._ensure_mutants(context)
        coverage = self._per_test_coverage(context)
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
        test_no_to_name, covered, killed, flaky_cells = (
            self._run_major_stable(context.sandbox, build_file)
        )
        test_nos_by_id: dict[str, set[int]] = {}
        for number, name in test_no_to_name.items():
            test_nos_by_id.setdefault(name, set()).add(number)
        ast_metadata = self._ast_metadata(
            context, relative_file, selected_mutants
        )

        rows: list[dict] = []
        for mutant in selected_mutants:
            mutant_no = mutant["mutant_no"]
            ast_depth, parent_type = ast_metadata.get(
                mutant_no, (0, "Unknown")
            )
            for test_id in context.tests:
                test_nos = test_nos_by_id.get(test_id, set())
                baseline_result = context.baseline_results.get(
                    test_id, "fail"
                )
                mutant_covered = any(
                    (test_no, mutant_no) in covered for test_no in test_nos
                )
                being_killed = any(
                    (test_no, mutant_no) in killed for test_no in test_nos
                )
                if not test_nos:
                    mutant_result = baseline_result
                    mutant_covered = False
                elif being_killed:
                    mutant_result = "fail"
                    mutant_covered = True
                elif mutant_covered:
                    mutant_result = "pass"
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
                        "ast_depth": ast_depth,
                        "parent_node_type": parent_type,
                        "test_covers_mutation": int(
                            line_covered or mutant_covered
                        ),
                        "baseline_test_result": baseline_result,
                        "outcome_changed": int(
                            mutant_result != baseline_result
                        ),
                    }
                )
        return rows, flaky_cells, 0
