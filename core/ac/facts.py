"""Schema and dependency rules for immutable findings and native records."""
from datetime import date, datetime, timedelta
import re

from . import paths
from .paths import Invalid

_NATIVE = {
    "object": (),
    "evidence": (),
    "claim": ("subject", "object", "evidence"),
    "question": ("options",),
    "decision": ("question_id", "choice", "rule_id", "evidence"),
    "uncertainty": ("depends_on", "evidence"),
    "uncertainty_update": ("uncertainty_id", "previous", "evidence"),
}
_TYPES = ("relation", "source")
_SOURCE_TYPES = ("service_code", "api", "warehouse", "etl", "bi", "sql_history",
                 "events", "documentation", "issues_conversations", "interview")


def _fields(value, required, optional=()):
    if not isinstance(value, dict) or set(required) - value.keys() or value.keys() - set(required) - set(optional):
        raise Invalid("invalid_fact")


def _short(value, max_length=240):
    if not isinstance(value, str) or not value.strip() or len(value) > max_length or not value.isprintable():
        raise Invalid("invalid_fact")


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise Invalid("invalid_fact")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise Invalid("invalid_fact") from exc


def _source(payload):
    from .records import _locator

    _fields(payload, ("source_type", "owner", "locator", "revision", "observed_at",
                      "evidence", "limitations", "priority", "depth"), ("destination",))
    if (payload["source_type"] not in _SOURCE_TYPES
            or payload["priority"] not in ("low", "normal", "high")
            or payload["depth"] not in ("metadata", "fragment")):
        raise Invalid("invalid_fact")
    _short(payload["owner"])
    locator = payload["locator"]
    if not isinstance(locator, dict) or _locator(locator) != locator:
        raise Invalid("invalid_fact")
    if not isinstance(payload["revision"], str) or not re.fullmatch(r"[0-9a-f]{64}", payload["revision"]):
        raise Invalid("invalid_fact")
    try:
        if datetime.fromisoformat(payload["observed_at"]).utcoffset() != timedelta(0):
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise Invalid("invalid_fact") from exc
    limits = payload["limitations"]
    if not isinstance(limits, list) or not 1 <= len(limits) <= 16:
        raise Invalid("invalid_fact")
    for item in limits:
        _short(item, 500)
    if "destination" in payload:
        paths.parts(payload["destination"])
    return {paths.identifier(payload["evidence"])}


def parse_fact(row):
    """Validate an input envelope and retain its exact per-type payload."""
    try:
        _fields(row, ("kind", "id", "type", "scope", "depends_on", "previous", "payload"))
        if row["kind"] != "fact" or row["type"] not in _TYPES:
            raise Invalid("invalid_fact")
        paths.identifier(row["id"])
        _short(row["scope"])
        if not isinstance(row["depends_on"], list):
            raise Invalid("invalid_fact")
        deps = {paths.identifier(dep) for dep in row["depends_on"]}
        if len(deps) != len(row["depends_on"]) or row["id"] in deps:
            raise Invalid("invalid_fact")
        payload = row["payload"]
        if row["type"] == "relation":
            _fields(payload, ("from", "to", "predicate", "valid_from", "valid_to"))
            required = {paths.identifier(payload["from"]), paths.identifier(payload["to"])}
            _short(payload["predicate"])
            start = _date(payload["valid_from"])
            if payload["valid_to"] is not None and _date(payload["valid_to"]) <= start:
                raise Invalid("invalid_fact")
        else:
            required = _source(payload)
        if row["previous"] is not None:
            required.add(paths.identifier(row["previous"]))
        if required - deps:
            raise Invalid("invalid_fact")
    except Invalid as exc:
        raise Invalid("invalid_fact") from exc
    return row.copy()


def references(row):
    """Return all record IDs needed to use a supported row."""
    kind = row.get("kind")
    if kind == "fact":
        result = set(row["depends_on"])
        if row["previous"]:
            result.add(row["previous"])
        payload = row["payload"]
        if row["type"] == "relation":
            return result | {payload["from"], payload["to"]}
        if row["type"] == "source":
            return result | {payload["evidence"]}
        raise Invalid("invalid_fact")
    if kind not in _NATIVE:
        raise Invalid("invalid_kind")
    result = set()
    for field in _NATIVE[kind]:
        value = row.get(field)
        if isinstance(value, list):
            result.update(value)
        elif value:
            result.add(value)
    return result


def proof_references(row):
    """Use evidence links for support, retaining version links separately."""
    if row["kind"] == "fact":
        return references(row) - {row["previous"]}
    if row["kind"] in ("claim", "decision"):
        return set(row["evidence"])
    return set()


def dependencies(rows, labels, *, pinned=None):
    """Combine required record references with inherited publication origins."""
    pinned = pinned or {}
    required = {}
    for name, row in rows.items():
        try:
            if row.get("kind") == "fact":
                parse_fact({k: v for k, v in row.items() if k != "freshness"})
            refs = set(pinned[name]) if name in pinned else references(row)
            required[name] = refs | set(labels.get(name, {}).get("origins", []))
        except Invalid:
            continue
    return required


def close_dependencies(rows, required):
    """Retain only rows with all required records in the same projection."""
    closed = {name: row for name, row in rows.items() if name in required}
    while True:
        rules = {r["rule_id"] for r in closed.values() if r["kind"] == "decision"}
        missing = {i for i, r in closed.items() if required[i] - closed.keys()
                   or (r["kind"] == "claim" and "applies_to" in r and i not in rules)}
        if not missing:
            return closed
        for i in missing:
            del closed[i]


def close_visibility(rows, labels, *, pinned=None):
    """Require authority guards in addition to the records a row depends on."""
    required = dependencies(rows, labels, pinned=pinned)
    for name, entry in labels.items():
        if isinstance(entry, dict):
            for guarded in entry.get("guards", []):
                if guarded in required:
                    required[guarded].add(name)
    return close_dependencies(rows, required)
