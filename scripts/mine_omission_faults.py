"""Mine and classify omission faults in the BugsInPy slice and QuixBugs.

For each bug, diff the buggy and fixed source and classify the fix:
- ``pure_add``      fix only adds code (no code line removed)
- ``net_insertion`` more code added than removed
- ``balanced``      same number of code lines added and removed
- ``net_removal``   more code removed than added
- ``no_code_change`` no code line changed (comments/strings only)

Added code is typed with the fixed file's AST (guard, return, raise, call,
assignment, control, function, class, import), and the insertion-point gaps
(buggy line numbers before which code is inserted) are recorded as omission
ground truth.

Output: artifacts/omission_faults.csv (one row per bug) + a printed summary.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import io
import re
import sys
import tokenize
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts._common import is_expressible
from scripts.build_bugs import BUGS_ROOT, WORK

QUIX = ROOT / "benchmarks" / "QuixBugs"
DEFAULT_PROJECTS = "tqdm,thefuck,black"

_CAT_MAP = {
    "If": {"guard"}, "IfExp": {"guard"},
    "Return": {"return"}, "Raise": {"raise"},
    "Call": {"call"},
    "Assign": {"assignment"}, "AnnAssign": {"assignment"}, "AugAssign": {"assignment"},
    "For": {"control"}, "AsyncFor": {"control"}, "While": {"control"},
    "Try": {"control"}, "With": {"control"}, "AsyncWith": {"control"},
    "FunctionDef": {"function"}, "AsyncFunctionDef": {"function"},
    "ClassDef": {"class"},
    "Import": {"import"}, "ImportFrom": {"import"},
}
_KIND_PRIORITY = (
    "function", "class", "guard", "control", "return", "raise",
    "call", "assignment", "import",
)


def _code_lines(source: str) -> set[int]:
    """1-indexed lines carrying real code tokens (not blank/comment/string-only)."""
    lines: set[int] = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type in (tokenize.NAME, tokenize.NUMBER, tokenize.OP):
                lines.update(range(tok.start[0], tok.end[0] + 1))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return lines


def _ast_categories(fixed_source: str, added_lines: set[int]) -> set[str]:
    if not added_lines:
        return set()
    try:
        tree = ast.parse(fixed_source)
    except (SyntaxError, ValueError):
        return set()
    cats: set[str] = set()
    for node in ast.walk(tree):
        if getattr(node, "lineno", None) in added_lines:
            cats |= _CAT_MAP.get(type(node).__name__, set())
    return cats


def _omission_kind(cats: set[str]) -> str:
    for kind in _KIND_PRIORITY:
        if kind in cats:
            return kind
    return "other" if cats else "none"


def _classify(minus: int, plus: int) -> str:
    if minus == 0 and plus == 0:
        return "no_code_change"
    if minus == 0:
        return "pure_add"
    if plus > minus:
        return "net_insertion"
    if plus == minus:
        return "balanced"
    return "net_removal"


def _diff_file(buggy_src: str, fixed_src: str) -> dict:
    """Diff one file; return counts, added-line AST categories and insert gaps."""
    buggy_lines = buggy_src.splitlines()
    fixed_lines = fixed_src.splitlines()
    buggy_code = _code_lines(buggy_src)
    fixed_code = _code_lines(fixed_src)

    minus = plus = 0
    added_fixed_lines: set[int] = set()
    gaps: list[int] = []
    matcher = difflib.SequenceMatcher(None, buggy_lines, fixed_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        removed = sum(1 for ln in range(i1 + 1, i2 + 1) if ln in buggy_code)
        added = {ln for ln in range(j1 + 1, j2 + 1) if ln in fixed_code}
        minus += removed
        plus += len(added)
        added_fixed_lines |= added
        if tag == "insert" and added:
            gaps.append(i1 + 1)
    return {
        "minus_code": minus,
        "plus_code": plus,
        "added_lines": added_fixed_lines,
        "gaps": gaps,
        "fixed_src": fixed_src,
    }


def _make_row(
    benchmark: str, source_version: str, project: str, bug: str,
    minus: int, plus: int, cats: set[str], gaps: list[int],
    corpus_info: dict,
) -> dict:
    classification = _classify(minus, plus)
    info = corpus_info.get(source_version, {})
    return {
        "benchmark": benchmark,
        "source_version": source_version,
        "project": project,
        "bug": bug,
        "minus_code": minus,
        "plus_code": plus,
        "classification": classification,
        "omission_like": classification in ("pure_add", "net_insertion"),
        "added_categories": ",".join(sorted(cats)),
        "omission_kind": _omission_kind(cats),
        "gaps": ",".join(str(g) for g in sorted(set(gaps))),
        "n_gaps": len(set(gaps)),
        "in_corpus": bool(info.get("in_corpus", False)),
        "expressible": info.get("expressible"),
        "n_fault_lines": int(info.get("n_fault_lines", 0)),
    }


def _corpus_info() -> dict:
    """Map source_version -> in_corpus / expressible / n_fault_lines."""
    info: dict[str, dict] = {}
    for pairs_path, faults_path in (
        (ROOT / "data" / "pairs.csv", ROOT / "data" / "fault_labels.csv"),
        (ROOT / "data" / "quixbugs" / "pairs.csv",
         ROOT / "data" / "quixbugs" / "fault_labels.csv"),
    ):
        if not (faults_path.exists() and pairs_path.exists()):
            continue
        pairs = pd.read_csv(pairs_path)
        faults = pd.read_csv(faults_path)
        for d in (pairs, faults):
            d["source_version"] = d["source_version"].astype(str)
            d["file"] = d["file"].astype(str)
        for vid, group in faults.groupby("source_version"):
            vid = str(vid)
            lines = [
                (str(f), int(line))
                for f, line in zip(group["file"], group["fault_line"])
            ]
            variant = pairs[pairs["source_version"] == vid]
            info[vid] = {
                "in_corpus": True,
                "expressible": is_expressible(variant, lines),
                "n_fault_lines": len(lines),
            }
    return info


def _mine_bugsinpy(projects: list[str], corpus: dict) -> tuple[list[dict], int]:
    rows: list[dict] = []
    skipped: list[str] = []
    for project in projects:
        bugs_dir = BUGS_ROOT / project / "bugs"
        if not bugs_dir.exists():
            continue
        for bug_dir in sorted(bugs_dir.iterdir(), key=lambda p: int(p.name) if p.name.isdigit() else 0):
            patch_path = bug_dir / "bug_patch.txt"
            if not patch_path.exists() or not bug_dir.name.isdigit():
                continue
            bug = int(bug_dir.name)
            vid = f"{project}-{bug}"
            buggy_root = WORK / f"{project}_{bug}" / project
            fixed_root = WORK / f"{project}_{bug}_fixed" / project
            if not (buggy_root.exists() and fixed_root.exists()):
                skipped.append(vid)
                continue
            files = re.findall(
                r"^diff --git a/(\S+) b/", patch_path.read_text(), flags=re.MULTILINE
            )
            minus = plus = 0
            cats: set[str] = set()
            gaps: list[int] = []
            for rel in dict.fromkeys(files):
                b = buggy_root / rel
                f = fixed_root / rel
                if not (b.exists() and f.exists()):
                    continue
                try:
                    res = _diff_file(
                        b.read_text(encoding="utf-8", errors="replace"),
                        f.read_text(encoding="utf-8", errors="replace"),
                    )
                except (OSError, ValueError):
                    continue
                minus += res["minus_code"]
                plus += res["plus_code"]
                cats |= _ast_categories(res["fixed_src"], res["added_lines"])
                gaps.extend(res["gaps"])
            rows.append(
                _make_row("BugsInPy", vid, project, str(bug), minus, plus, cats, gaps, corpus)
            )
        # end bugs
    return rows, len(skipped)


def _mine_quixbugs(corpus: dict) -> tuple[list[dict], int]:
    rows: list[dict] = []
    skipped = 0
    fault_labels = ROOT / "data" / "quixbugs" / "fault_labels.csv"
    if not fault_labels.exists():
        return rows, 0
    versions = pd.read_csv(fault_labels)["source_version"].astype(str).unique()
    for vid in versions:
        prog = vid.removeprefix("quixbugs-")
        buggy = QUIX / "python_programs" / f"{prog}.py"
        fixed = QUIX / "correct_python_programs" / f"{prog}.py"
        if not (buggy.exists() and fixed.exists()):
            skipped += 1
            continue
        try:
            res = _diff_file(
                buggy.read_text(encoding="utf-8", errors="replace"),
                fixed.read_text(encoding="utf-8", errors="replace"),
            )
        except (OSError, ValueError):
            skipped += 1
            continue
        cats = _ast_categories(res["fixed_src"], res["added_lines"])
        rows.append(
            _make_row(
                "QuixBugs", vid, "quixbugs", prog,
                res["minus_code"], res["plus_code"], cats, res["gaps"], corpus,
            )
        )
    return rows, skipped


def _summarize(df: pd.DataFrame, label: str, skipped: int) -> None:
    sub = df[df["benchmark"] == label]
    print(f"\n=== {label} ({len(sub)} bugs analyzed, {skipped} skipped) ===")
    if sub.empty:
        return
    print("classification:", sub["classification"].value_counts().to_dict())
    om = sub[sub["omission_like"]]
    print(f"omission_like: {len(om)}/{len(sub)} "
          f"(pure_add {int((om['classification']=='pure_add').sum())}, "
          f"net_insertion {int((om['classification']=='net_insertion').sum())})")
    print("omission_kind (omission_like):", om["omission_kind"].value_counts().to_dict())
    print("in_corpus:", int(om["in_corpus"].sum()), "| expressible:",
          int((om["expressible"] == True).sum()),  # noqa: E712
          "| not in corpus:", int((~om["in_corpus"]).sum()))
    pure = sub[sub["classification"] == "pure_add"]
    if not pure.empty:
        print("pure_add bugs:", ", ".join(pure["source_version"].tolist()))
    print("gaps (omission_like):", int(om["n_gaps"].sum()),
          "| bugs with gaps:", int((om["n_gaps"] > 0).sum()))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--projects", default=DEFAULT_PROJECTS,
                    help="comma-separated BugsInPy projects (default: tqdm,thefuck,black)")
    ap.add_argument("--out", type=Path, default=ROOT / "artifacts" / "omission_faults.csv")
    ap.add_argument("--no-quixbugs", action="store_true")
    args = ap.parse_args()

    corpus = _corpus_info()
    projects = [p.strip() for p in args.projects.split(",") if p.strip()]
    bp_rows, bp_skipped = _mine_bugsinpy(projects, corpus)
    q_rows, q_skipped = ([] , 0)
    if not args.no_quixbugs:
        q_rows, q_skipped = _mine_quixbugs(corpus)

    df = pd.DataFrame(bp_rows + q_rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    _summarize(df, "BugsInPy", bp_skipped)
    if not args.no_quixbugs:
        _summarize(df, "QuixBugs", q_skipped)
    print(f"\nWrote {len(df)} rows -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
