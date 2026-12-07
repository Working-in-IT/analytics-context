"""Discover method metadata and order its hard dependencies."""

import heapq
import json
from pathlib import Path
import re
import stat

from core.ac.paths import key, parts, windows_name


_ENTRIES = {"setup", "collect", "review", "context", "check", "refresh", "generate-skill"}
_METHOD_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_SOURCE_ID = re.compile(r"[PC][0-9]{2}")


def _ids(values, label, pattern=_METHOD_ID):
    if not isinstance(values, list) or any(
        not isinstance(value, str) or not pattern.fullmatch(value) for value in values
    ):
        raise ValueError(f"Invalid {label}")
    return values


def _graph(index):
    if (not isinstance(index, dict) or type(index.get("version")) is not int
            or index["version"] != 1 or not isinstance(index.get("methods"), list)):
        raise ValueError("Invalid method catalog format")

    dependencies = {}
    for method in index["methods"]:
        if not isinstance(method, dict):
            raise ValueError("Invalid method record")
        method_id, = _ids([method.get("id")], "method ID")
        if method_id in dependencies:
            raise ValueError(f"Duplicate method ID: {method_id}")
        required = _ids(method.get("dependencies"), f"{method_id} dependencies")
        dependencies[method_id] = set(required)
        if len(required) != len(dependencies[method_id]):
            raise ValueError(f"Duplicate dependency for {method_id}")

    missing = set().union(*dependencies.values()) - dependencies.keys()
    if missing:
        raise ValueError(f"Unknown required methods: {', '.join(sorted(missing))}")
    return dependencies


def _order(dependencies):
    dependents = {method_id: [] for method_id in dependencies}
    remaining = {method_id: len(required) for method_id, required in dependencies.items()}
    for method_id, required in dependencies.items():
        for prerequisite in required:
            dependents[prerequisite].append(method_id)
    ready = [method_id for method_id, count in remaining.items() if count == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        method_id = heapq.heappop(ready)
        order.append(method_id)
        for dependent in dependents[method_id]:
            remaining[dependent] -= 1
            if remaining[dependent] == 0:
                heapq.heappush(ready, dependent)
    if len(order) != len(dependencies):
        raise ValueError("Cyclic method dependencies")
    return order


def _unique_fields(fields):
    result = {}
    for name, value in fields:
        if name in result:
            raise ValueError(f"Duplicate catalog field: {name}")
        result[name] = value
    return result


def _child(parent, name, *, directory=False):
    """Match the spelling portably and refuse links below the source root."""
    matches = [child for child in parent.iterdir() if key(child.name) == key(name)]
    if not matches:
        raise ValueError(f"Missing catalog path: {parent / name}")
    child = matches[0]
    if len(matches) != 1 or child.name != name:
        raise ValueError(f"Ambiguous catalog path: {parent / name}")
    info = child.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if (not expected(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"Invalid catalog path type: {child}")
    if not directory and info.st_nlink != 1:
        raise ValueError(f"Multiply linked source file: {child}")
    return child


def _guide_path(methods, value):
    names = parts(value)
    if len(names) < 2 or names[0] != "library" or not names[-1].endswith(".md"):
        raise ValueError(f"Invalid method guide path: {value!r}")
    for name in names:
        windows_name(name)
    folder = methods
    for name in names[:-1]:
        folder = _child(folder, name, directory=True)
    return _child(folder, names[-1])


def _validate_metadata(method):
    method_id = method["id"]
    entries = _ids(method.get("entries"), f"{method_id} entry points")
    if len(entries) != len(set(entries)) or set(entries) - _ENTRIES:
        raise ValueError(f"Invalid entry points for {method_id}")
    revision = method.get("revision")
    if type(revision) is not int or revision < 1:
        raise ValueError(f"Invalid revision for {method_id}")
    for field in ("trigger", "produces", "permission"):
        value = method.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Invalid {field} for {method_id}")
    required = method.get("requires")
    if not isinstance(required, list) or any(
        not isinstance(value, str) or not value.strip() for value in required
    ):
        raise ValueError(f"Invalid required inputs for {method_id}")
    _ids(method.get("cases"), f"{method_id} source cases", _SOURCE_ID)
    _ids(method.get("profiles"), f"{method_id} profiles")
    _ids(method.get("collaborators", []), f"{method_id} optional collaborators")


def catalog(root: Path) -> dict:
    """Load root/methods/index.json and validate guide locations without opening them.

    Guide paths are relative to root/methods and use the exact filename spelling.
    A skill-local copy retains these paths relative to its references directory,
    with its index at library/index.json.
    """
    try:
        methods = _child(root, "methods", directory=True)
        index_file = _child(methods, "index.json")
        index = json.loads(index_file.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
        _order(_graph(index))
        guides = set()
        for method in index["methods"]:
            _validate_metadata(method)
            guide = _guide_path(methods, method.get("path"))
            if guide in guides:
                raise ValueError(f"Duplicate method guide: {method['path']}")
            guides.add(guide)
        return index
    except OSError as error:
        raise ValueError(f"Cannot read method catalog: {error}") from error


def closure(index: dict, ids: list[str]) -> list[str]:
    """Return each selected method and hard dependency once, prerequisites first.

    At each step the smallest ready method ID sorts first. Optional collaborators
    never participate in the graph and may refer to a method that has not landed.
    """
    dependencies = _graph(index)
    pending = _ids(ids, "selected methods").copy()
    unknown = set(pending) - dependencies.keys()
    if unknown:
        raise ValueError(f"Unknown selected methods: {', '.join(sorted(unknown))}")

    order = _order(dependencies)
    selected = set()
    while pending:
        method_id = pending.pop()
        if method_id not in selected:
            selected.add(method_id)
            pending.extend(dependencies[method_id])
    return [method_id for method_id in order if method_id in selected]
