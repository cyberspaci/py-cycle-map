#!/usr/bin/env python3
"""Map statically resolvable in-tree Python imports and report cyclic groups."""
from __future__ import annotations

import argparse
import ast
import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

SKIP_DIRS = {".git", ".hg", ".svn", "__pycache__", ".venv", "venv", "node_modules", "build", "dist"}


def _source_files(root: Path) -> List[Path]:
    found: List[Path] = []
    for current, dirs, files in os.walk(str(root), followlinks=False):
        dirs[:] = sorted(name for name in dirs if name not in SKIP_DIRS)
        for name in sorted(files):
            if name.endswith(".py"):
                found.append(Path(current) / name)
    return sorted(found, key=lambda p: p.relative_to(root).as_posix())


def _module_for(path: Path, root: Path) -> Optional[str]:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    # The scan root has no importable name if it is itself __init__.py.
    if not parts:
        return None
    return ".".join(parts)


def _cycles(graph: Dict[str, Set[str]]) -> List[List[str]]:
    """Return strongly connected import groups that contain a cycle."""
    index = 0
    indices: Dict[str, int] = {}
    low: Dict[str, int] = {}
    stack: List[str] = []
    on_stack: Set[str] = set()
    groups: List[List[str]] = []

    def visit(node: str) -> None:
        nonlocal index
        indices[node] = low[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for neighbor in sorted(graph.get(node, set())):
            if neighbor not in indices:
                visit(neighbor)
                low[node] = min(low[node], low[neighbor])
            elif neighbor in on_stack:
                low[node] = min(low[node], indices[neighbor])
        if low[node] == indices[node]:
            group: List[str] = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                group.append(member)
                if member == node:
                    break
            group.sort()
            if len(group) > 1 or node in graph.get(node, set()):
                groups.append(group)

    for node in sorted(graph):
        if node not in indices:
            visit(node)
    return sorted(groups)


def analyze(root_path: str) -> dict:
    root = Path(root_path).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("scan path must be a directory")

    candidates: Dict[str, List[Path]] = {}
    warnings: Set[str] = set()
    for path in _source_files(root):
        module = _module_for(path, root)
        if module is None:
            warnings.add("Skipped root-level __init__.py because the scan root has no package name")
            continue
        candidates.setdefault(module, []).append(path)

    module_paths: Dict[str, Path] = {}
    for module, paths in sorted(candidates.items()):
        paths.sort(key=lambda p: p.relative_to(root).as_posix())
        module_paths[module] = paths[0]
        if len(paths) > 1:
            names = ", ".join(p.relative_to(root).as_posix() for p in paths)
            warnings.add("Duplicate module %s maps to multiple files: %s; used %s" % (
                module, names, paths[0].relative_to(root).as_posix()))

    known = set(module_paths)
    graph: Dict[str, Set[str]] = {module: set() for module in known}
    parse_errors: List[dict] = []
    edges: Set[Tuple[str, str]] = set()

    def resolve(name: str) -> Optional[str]:
        if not name:
            return None
        bits = name.split(".")
        for end in range(len(bits), 0, -1):
            candidate = ".".join(bits[:end])
            if candidate in known:
                return candidate
        return None

    for module in sorted(module_paths):
        path = module_paths[module]
        relative_path = path.relative_to(root).as_posix()
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=relative_path)
        except SyntaxError as exc:
            parse_errors.append({"path": relative_path, "line": exc.lineno, "message": exc.msg})
            continue
        except (OSError, UnicodeDecodeError) as exc:
            parse_errors.append({"path": relative_path, "line": None, "message": str(exc)})
            continue

        for node in ast.walk(tree):
            targets: List[str] = []
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = resolve(alias.name)
                    if target:
                        targets.append(target)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    is_package_file = path.name == "__init__.py"
                    package_parts = module.split(".") if is_package_file else module.split(".")[:-1]
                    if not package_parts or node.level > len(package_parts) + 1:
                        warnings.add("Invalid relative import at %s:%s" % (relative_path, node.lineno))
                        continue
                    keep = len(package_parts) - node.level + 1
                    base_parts = package_parts[:keep]
                    if base:
                        base_parts.extend(base.split("."))
                    base = ".".join(base_parts)
                parent = resolve(base)
                for alias in node.names:
                    if alias.name == "*":
                        if parent:
                            targets.append(parent)
                        continue
                    child = resolve(".".join(part for part in (base, alias.name) if part))
                    if child:
                        targets.append(child)
                    elif parent:
                        targets.append(parent)
            for target in targets:
                edges.add((module, target))
                graph[module].add(target)

    ordered_edges = [{"from": source, "to": target} for source, target in sorted(edges)]
    modules = [{"name": name, "path": module_paths[name].relative_to(root).as_posix()}
               for name in sorted(module_paths)]
    errors = sorted(parse_errors, key=lambda item: (item["path"], item["line"] or 0, item["message"]))
    return {
        "root": str(root),
        "modules": modules,
        "edges": ordered_edges,
        "cycles": _cycles(graph),
        "parse_errors": errors,
        "warnings": sorted(warnings),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Map statically resolvable local Python imports and find cyclic groups.")
    parser.add_argument("path", help="project directory to scan")
    parser.add_argument("--format", choices=("text", "json"), default="text",
                        help="output format (default: text)")
    parser.add_argument("--fail-on-cycles", action="store_true",
                        help="exit with status 1 when an import cycle is found")
    args = parser.parse_args(argv)
    try:
        report = analyze(args.path)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    if args.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("Python import map: %s" % report["root"])
        print("Modules: %d | local import edges: %d | cyclic groups: %d | parse errors: %d" % (
            len(report["modules"]), len(report["edges"]), len(report["cycles"]), len(report["parse_errors"])))
        for cycle in report["cycles"]:
            print("CYCLE: " + " -> ".join(cycle))
        for error in report["parse_errors"]:
            where = "%s:%s" % (error["path"], error["line"]) if error["line"] else error["path"]
            print("PARSE ERROR: %s: %s" % (where, error["message"]))
        for warning in report["warnings"]:
            print("WARNING: " + warning)
        if not report["cycles"] and not report["parse_errors"]:
            print("No cycles or parse errors found.")
    return 1 if args.fail_on_cycles and report["cycles"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
