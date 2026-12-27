"""Heuristic first-order expressibility estimate for Defects4J bugs.

Parses each bug's ``patches/<bug>.src.patch`` (from a local Defects4J
framework checkout) and classifies the fix shape and the removed fault-line
content:

- classification: pure_add / net_insertion / balanced / net_removal / no_code_change
- shape: no_code_change / pure_add / local_edit / structural
- categories: textual constructs on the removed (buggy) code lines
  (guard, operator, literal, return, assignment, call, control, ...)
- has_mutatable_fault_line: a removed line with a token a first-order
  operator could mutate
- likely_expressible: local in-place small edit (conservative lower estimate)
- broad_expressible: has_mutatable_fault_line (upper estimate)

This is a *patch-shape heuristic* (no execution); see the literature coupling
numbers in docs/DEFECTS4J_REPLICATION_SPEC.md for comparison.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_D4J = ROOT / "benchmarks" / "work" / "_defects4j_framework"

_CAT_PATTERNS = {
    "guard": r"\b(if|else\s+if|switch)\b|\?",
    "operator": r"(==|!=|<=|>=|&&|\|\||<<|>>|(?<![<>])[+\-*/%&|^~](?![=])|[<>])",
    "literal": r"\b(true|false|null)\b|\b\d+(\.\d+)?[lLfFdD]?\b|\"[^\"]*\"|'[^']'",
    "return": r"\breturn\b",
    "assignment": r"(?<![=!<>])=(?!=)|[+\-*/%&|^]=",
    "call": r"\b\w+\s*\(",
    "control": r"\b(for|while|do|case|break|continue|try|catch|finally|throw|synchronized)\b",
    "method_or_class": r"\b(class|interface|enum|extends|implements|public|private|protected|static|abstract|final|void)\b",
    "new": r"\bnew\b",
    "unary": r"(\+\+|--|!(?!=)|~)",
}
_MUTABLE_RE = re.compile(
    r"(==|!=|<=|>=|&&|\|\||<<|>>|[+\-*/%&|^~]=?|[<>]|\+\+|--|!(?!=)|"
    r"\b(true|false|null|return|if|else|while|for|switch|case|do|break|"
    r"continue|try|catch|throw|new|instanceof|this)\b|"
    r"\b\d+(\.\d+)?[lLfFdD]?\b|\"[^\"]*\"|'[^']'|"
    r"(?<![=!<>])=(?!=)|\b\w+\s*\()"
)
_DECL_RE = re.compile(r"^(package|import)\b")
_COMMENT_RE = re.compile(r"^(\s*//|\s*/\*|\s*\*|\s*\*/\s*$)")


def _strip(line: str) -> str:
    """Return the code text of a Java line, or '' for blank/comment/annotation."""
    text = line.strip()
    if not text or _COMMENT_RE.match(text) or text.startswith("@"):
        return ""
    text = re.sub(r"//.*$", "", text).strip()
    return text


def _cats(lines: list[str]) -> set[str]:
    cats = set()
    joined = "\n".join(lines)
    for name, pattern in _CAT_PATTERNS.items():
        if re.search(pattern, joined):
            cats.add(name)
    return cats


def _is_mutatable(line: str) -> bool:
    return bool(line) and not _DECL_RE.match(line) and bool(_MUTABLE_RE.search(line))


def parse_patch(text: str) -> dict:
    """Parse a Defects4J ``src.patch``.

    Note: Defects4J ships ``src.patch`` as the *reverse* diff (fixed -> buggy),
    because checkout derives the buggy revision by applying it to the fixed
    revision. In that patch, ``-`` lines are fixed-side additions and ``+``
    lines are the buggy-side lines the fix removes/changes. We normalize to
    buggy -> fixed semantics here: ``removed`` = buggy lines changed/removed by
    the fix (patch ``+`` lines), ``added`` = fix lines (patch ``-`` lines).
    """
    files: set[str] = set()
    removed: list[str] = []
    added: list[str] = []
    hunks = 0
    for raw in text.splitlines():
        if raw.startswith("diff --git "):
            m = re.match(r"diff --git a/(\S+) b/(\S+)", raw)
            if m:
                files.add(m.group(2))
            continue
        if raw.startswith("@@"):
            hunks += 1
            continue
        if raw.startswith("--- ") or raw.startswith("+++ "):
            continue
        if raw.startswith("+"):
            # Buggy-side line (fix removes/changes it) in the reverse patch.
            s = _strip(raw[1:])
            if s:
                removed.append(s)
        elif raw.startswith("-"):
            # Fixed-side line (fix adds/changes it) in the reverse patch.
            s = _strip(raw[1:])
            if s:
                added.append(s)
    minus = len(removed)
    plus = len(added)
    if minus == 0 and plus == 0:
        classification = "no_code_change"
    elif minus == 0:
        classification = "pure_add"
    elif plus > minus:
        classification = "net_insertion"
    elif plus == minus:
        classification = "balanced"
    else:
        classification = "net_removal"
    has_fault_line = minus > 0
    mutable = any(_is_mutatable(line) for line in removed)
    if classification == "no_code_change":
        shape = "no_code_change"
    elif classification == "pure_add":
        shape = "pure_add"
    elif minus <= 3 and plus <= 4 and hunks <= 2 and mutable:
        shape = "local_edit"
    else:
        shape = "structural"
    return {
        "files": len(files),
        "n_hunks": hunks,
        "minus_code": minus,
        "plus_code": plus,
        "classification": classification,
        "shape": shape,
        "categories": ",".join(sorted(_cats(removed))),
        "has_fault_line": has_fault_line,
        "has_mutatable_fault_line": mutable,
        "likely_expressible": shape == "local_edit",
        "broad_expressible": mutable,
    }


def _projects(d4j: Path) -> list[Path]:
    projects_dir = d4j / "framework" / "projects"
    return sorted(
        p for p in projects_dir.iterdir()
        if p.is_dir() and (p / "patches").exists()
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--d4j-root", type=Path, default=DEFAULT_D4J)
    ap.add_argument("--out", type=Path,
                    default=ROOT / "artifacts" / "defects4j_expressibility.csv")
    ap.add_argument("--projects", default="",
                    help="comma-separated project names (default: all)")
    args = ap.parse_args()

    if not (args.d4j_root / "framework" / "projects").exists():
        print(f"Defects4J framework not found at {args.d4j_root}\n"
              f"Clone: git clone --depth 1 https://github.com/rjust/defects4j.git {args.d4j_root}")
        return 1
    wanted = {p.strip() for p in args.projects.split(",") if p.strip()}
    rows = []
    skipped_deprecated = 0
    for project_dir in _projects(args.d4j_root):
        project = project_dir.name
        if wanted and project not in wanted:
            continue
        active_path = project_dir / "active-bugs.csv"
        active = None
        if active_path.exists():
            active = set(pd.read_csv(active_path)["bug.id"].astype(str))
        for patch_path in sorted(project_dir.glob("patches/*.src.patch")):
            bug = patch_path.name.split(".src.patch")[0]
            if active is not None and bug not in active:
                skipped_deprecated += 1
                continue
            rec = parse_patch(patch_path.read_text(encoding="utf-8", errors="replace"))
            rec.update(project=project, bug=bug, source_version=f"{project}-{bug}")
            rows.append(rec)
    df = pd.DataFrame(rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)

    cols = ["project", "bug", "source_version", "files", "n_hunks", "minus_code",
            "plus_code", "classification", "shape", "categories", "has_fault_line",
            "has_mutatable_fault_line", "likely_expressible", "broad_expressible"]
    df = df[cols]

    n = len(df)
    print(f"Defects4J bugs analyzed: {n} across {df.project.nunique()} projects "
          f"(skipped {skipped_deprecated} deprecated patches)\n")
    print("classification:", df.classification.value_counts().to_dict())
    print("shape:", df["shape"].value_counts().to_dict())
    print(f"has_mutatable_fault_line: {int(df.has_mutatable_fault_line.sum())}/{n} "
          f"({df.has_mutatable_fault_line.mean():.0%})")
    print(f"likely_expressible (local_edit): {int(df.likely_expressible.sum())}/{n} "
          f"({df.likely_expressible.mean():.0%})")
    print(f"broad_expressible (mutatable fault line): {int(df.broad_expressible.sum())}/{n} "
          f"({df.broad_expressible.mean():.0%})")

    cat_counts = {}
    for c in ["guard", "operator", "literal", "return", "assignment", "call",
              "control", "method_or_class", "new", "unary"]:
        cat_counts[c] = int(df.categories.fillna("").str.contains(c).sum())
    print("category counts:", cat_counts)
    print("\nper-project likely_expressible (%):")
    per = df.groupby("project").agg(
        n=("source_version", "size"),
        likely=("likely_expressible", "mean"),
        broad=("broad_expressible", "mean"),
    ).sort_values("likely", ascending=False)
    print((per.assign(likely=(per.likely * 100).round(0),
                      broad=(per.broad * 100).round(0))).to_string())
    print(f"\nWrote {n} rows -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
