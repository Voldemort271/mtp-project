"""Static propagation/observability features for mutated source lines.

Each feature is computed from a file's AST and describes whether a mutation on
a line can propagate to an observable test outcome:

- control context: in an ``if``/``while``/``assert`` condition, a loop, a branch;
- direct observation: the line is a ``return`` / ``raise`` / ``assert``;
- data flow: a name on the line flows to a ``return`` / ``assert`` / condition,
  or is used later in the same scope;
- call, control depth, module-level, and enclosing-function shape.

Static only (no execution); merged onto existing pair rows by
``(source_version, file, line_number)``.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator

import pandas as pd

FLOW_FEATURE_COLUMNS = (
    "flow_in_condition",
    "flow_in_loop",
    "flow_in_branch",
    "flow_is_return",
    "flow_is_raise",
    "flow_is_assert",
    "flow_feeds_return",
    "flow_feeds_assert",
    "flow_feeds_condition",
    "flow_used_later",
    "flow_has_call",
    "flow_control_depth",
    "flow_module_level",
    "flow_function_returns",
    "flow_function_has_assert",
    "flow_function_stmts",
)

_SCOPE_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef)
_CONTROL_TYPES = tuple(
    getattr(ast, name)
    for name in ("If", "For", "AsyncFor", "While", "Try", "With", "AsyncWith", "Match")
    if hasattr(ast, name)
)


def _parents(tree: ast.AST) -> dict[int, ast.AST]:
    parent: dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[id(child)] = node
    return parent


def _walk_scope(scope: ast.AST) -> Iterator[ast.AST]:
    """Walk a scope without descending into nested functions/classes."""
    stack = [scope]
    while stack:
        node = stack.pop()
        yield node
        for child in ast.iter_child_nodes(node):
            if child is not scope and isinstance(
                child, (*_SCOPE_TYPES, ast.ClassDef)
            ):
                continue
            stack.append(child)


def _scope_stats(scope: ast.AST) -> dict:
    loads: list[tuple[int, str]] = []
    return_names: set[str] = set()
    assert_names: set[str] = set()
    cond_names: set[str] = set()
    n_returns = 0
    n_asserts = 0
    n_stmts = 0
    for node in _walk_scope(scope):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            loads.append((node.lineno, node.id))
        if isinstance(node, ast.Return):
            n_returns += 1
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                    return_names.add(sub.id)
        if isinstance(node, ast.Assert):
            n_asserts += 1
            for sub in ast.walk(node.test):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                    assert_names.add(sub.id)
        if isinstance(node, (ast.If, ast.While, ast.IfExp, ast.Assert)):
            for sub in ast.walk(node.test):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                    cond_names.add(sub.id)
        if isinstance(node, ast.stmt):
            n_stmts += 1
    return {
        "loads": loads,
        "return_names": return_names,
        "assert_names": assert_names,
        "cond_names": cond_names,
        "n_returns": n_returns,
        "n_asserts": n_asserts,
        "n_stmts": n_stmts,
    }


def flow_features(source: str) -> dict[int, dict[str, int]]:
    """Return ``{line_number: {feature: int}}`` for every AST line in ``source``."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return {}
    parent = _parents(tree)
    line_nodes: dict[int, list[ast.AST]] = {}
    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", None)
        if lineno is None:
            continue
        end = getattr(node, "end_lineno", None) or lineno
        for line in range(lineno, end + 1):
            line_nodes.setdefault(line, []).append(node)

    scope_cache: dict[int, dict] = {}

    def scope_of(node: ast.AST) -> ast.AST:
        current = node
        while id(current) in parent:
            current = parent[id(current)]
            if isinstance(current, _SCOPE_TYPES):
                return current
        return tree

    def stats_for(scope: ast.AST) -> dict:
        key = id(scope)
        if key not in scope_cache:
            scope_cache[key] = _scope_stats(scope)
        return scope_cache[key]

    result: dict[int, dict[str, int]] = {}
    for line, nodes in line_nodes.items():
        in_condition = in_loop = in_branch = False
        control_depth = 0
        is_return = is_raise = is_assert = False
        has_call = False
        for node in nodes:
            if isinstance(node, ast.Return):
                is_return = True
            elif isinstance(node, ast.Raise):
                is_raise = True
            elif isinstance(node, ast.Assert):
                is_assert = True
            if isinstance(node, ast.Call):
                has_call = True
            child = node
            current = node
            depth = 0
            while id(current) in parent:
                p = parent[id(current)]
                if isinstance(p, ast.If):
                    if child is p.test:
                        in_condition = True
                    elif child in p.body or child in p.orelse:
                        in_branch = True
                elif isinstance(p, ast.While):
                    if child is p.test:
                        in_condition = True
                    else:
                        in_loop = True
                elif isinstance(p, ast.IfExp):
                    if child is p.test:
                        in_condition = True
                    else:
                        in_branch = True
                elif isinstance(p, ast.Assert):
                    if child is p.test:
                        in_condition = True
                elif isinstance(p, (ast.For, ast.AsyncFor)):
                    in_loop = True
                elif isinstance(p, (ast.Try, ast.With, ast.AsyncWith)):
                    in_branch = True
                elif hasattr(ast, "Match") and isinstance(p, ast.Match):
                    in_branch = True
                elif isinstance(
                    p, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
                ):
                    in_loop = True
                if isinstance(p, _CONTROL_TYPES):
                    depth += 1
                child = current
                current = p
            control_depth = max(control_depth, depth)
        names_at_line = {
            node.id
            for node in nodes
            if isinstance(node, ast.Name)
        }
        # A line can contain nodes from several scopes (e.g. a span node that
        # starts on an outer line); use the innermost enclosing function if any.
        line_scopes = {id(scope_of(node)): scope_of(node) for node in nodes}
        function_scopes = [s for s in line_scopes.values() if s is not tree]
        scope = (
            max(function_scopes, key=lambda s: getattr(s, "lineno", 0))
            if function_scopes
            else tree
        )
        stats = stats_for(scope)
        used_later = any(
            ln > line and name in names_at_line for ln, name in stats["loads"]
        )
        feeds_return = bool(names_at_line & stats["return_names"]) or is_return
        feeds_assert = bool(names_at_line & stats["assert_names"]) or is_assert
        feeds_condition = bool(names_at_line & stats["cond_names"]) or in_condition
        module_level = scope is tree
        result[line] = {
            "flow_in_condition": int(in_condition),
            "flow_in_loop": int(in_loop),
            "flow_in_branch": int(in_branch),
            "flow_is_return": int(is_return),
            "flow_is_raise": int(is_raise),
            "flow_is_assert": int(is_assert),
            "flow_feeds_return": int(feeds_return),
            "flow_feeds_assert": int(feeds_assert),
            "flow_feeds_condition": int(feeds_condition),
            "flow_used_later": int(used_later),
            "flow_has_call": int(has_call),
            "flow_control_depth": int(control_depth),
            "flow_module_level": int(module_level),
            "flow_function_returns": int(stats["n_returns"]),
            "flow_function_has_assert": int(stats["n_asserts"] > 0),
            "flow_function_stmts": int(stats["n_stmts"]),
        }
    return result


def attach_flow_features(
    pairs: pd.DataFrame,
    source_resolver: Callable[[str, str], str | None],
) -> pd.DataFrame:
    """Return a copy of ``pairs`` with static flow features joined by line."""
    out = pairs.copy()
    lookup: dict[tuple[str, str, int], dict[str, int]] = {}
    for source_version, file in (
        out[["source_version", "file"]].drop_duplicates().itertuples(index=False)
    ):
        source = source_resolver(str(source_version), str(file))
        if not source:
            continue
        for line, features in flow_features(source).items():
            lookup[(str(source_version), str(file), int(line))] = features
    keys = list(
        zip(
            out["source_version"].astype(str),
            out["file"].astype(str),
            out["line_number"].astype(int),
        )
    )
    for column in FLOW_FEATURE_COLUMNS:
        out[column] = [lookup.get(key, {}).get(column, 0) for key in keys]
    return out
