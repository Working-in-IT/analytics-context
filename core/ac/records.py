"""Validate proposals and prepare immutable, dependency-labelled writes."""
from datetime import datetime, timezone
from graphlib import CycleError, TopologicalSorter
import json
import re

from . import facts, links, paths, workspace
from .paths import Conflict, Invalid, canonical, digest, identifier, locked


class SchemaError(Invalid):
    """Public detail. Use only schema constants and submitted array indices."""

    def __init__(self, pointer, expected, reason="invalid_fields"):
        super().__init__(reason)
        self.detail = {"pointer": pointer, "expected": expected}


class InvalidEncoding(Invalid):
    """The selected source fragment cannot be read as UTF-8."""


def _fields(obj, required, optional="", *, pointer=""):
    keys = set(required.split())
    if not isinstance(obj, dict) or keys - obj.keys() or obj.keys() - keys - set(optional.split()):
        expected = "Required fields: " + required
        if optional:
            expected += ". Optional fields: " + optional
        raise SchemaError(pointer, expected)


def _text(value, pointer=None):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        if pointer is not None:
            raise SchemaError(pointer, "Nonempty string without NUL", "invalid_text")
        raise Invalid("invalid_text")
    return value


def _id(value, pointer, kind=""):
    try:
        return identifier(value)
    except Invalid as exc:
        raise SchemaError(pointer, f"Expected {kind}ID matching [A-Za-z0-9][A-Za-z0-9_.-]{{0,119}}",
                          "invalid_id") from exc


def _strings(values, pointer):
    if not isinstance(values, list):
        raise SchemaError(pointer, "An array of nonempty strings", "invalid_list")
    for i, value in enumerate(values):
        _text(value, f"{pointer}/{i}")


def _refs(values, pointer, kind):
    expected = f"An array of unique {kind} IDs"
    if not isinstance(values, list):
        raise SchemaError(pointer, expected, "invalid_list")
    seen = set()
    for i, value in enumerate(values):
        _id(value, f"{pointer}/{i}", kind + " ")
        if value in seen:
            raise SchemaError(f"{pointer}/{i}", expected, "duplicate_reference")
        seen.add(value)
    return values


_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def _headings(lines):
    fence = None
    for i, line in enumerate(lines):
        mark = _FENCE.match(line)
        if fence:
            if (mark and mark[1][0] == fence[0] and len(mark[1]) >= len(fence)
                    and not mark[2].strip()):
                fence = None
        elif mark and (mark[1][0] == "~" or "`" not in mark[2]):
            fence = mark[1]
        elif heading := _HEADING.match(line):
            title = re.sub(r"[ \t]+#+$", "", heading[2]).strip()
            yield i, len(heading[1]), heading[1] + " " + title


def _locator(obj):
    if not isinstance(obj, dict):
        raise Invalid("invalid_locator")
    loc = {k: obj[k] for k in ("path", "section", "lines") if k in obj}
    paths.parts(loc.get("path"))
    if "section" in loc:
        if "lines" in loc or not _HEADING.fullmatch(_text(loc["section"])):
            raise Invalid("invalid_locator")
    elif "lines" in loc:
        pair = loc["lines"]
        if (not isinstance(pair, list) or len(pair) != 2 or any(type(n) is not int for n in pair)
                or not 1 <= pair[0] <= pair[1]):
            raise Invalid("invalid_locator")
    elif not loc["path"].lower().endswith(".csv"):
        raise Invalid("invalid_locator")
    return loc


def _fragment_and_span(raw, loc):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InvalidEncoding("invalid_encoding") from exc
    lines = text.splitlines(keepends=True)
    if "lines" in loc:
        lo, hi = loc["lines"]
        if hi > len(lines):
            raise Conflict("missing_lines")
        return "".join(lines[lo-1:hi]), (lo - 1, hi)
    if "section" not in loc:
        return text, (0, len(lines))
    headings = list(_headings(lines))
    matches = [(i, depth) for i, depth, name in headings if name == loc["section"]]
    if len(matches) != 1:
        raise Conflict("missing_or_ambiguous_section")
    start, depth = matches[0]
    end = next((i for i, level, _ in headings if i > start and level <= depth), len(lines))
    # Separator blank lines belong to neither neighbouring section.
    return "".join(lines[start:end]).rstrip("\r\n"), (start, end)


def _fragment(raw, loc):
    return _fragment_and_span(raw, loc)[0]


def publication_sections(writes, additions):
    sections = {}
    for addition in additions:
        path, heading = addition["path"], "## " + addition["heading"]
        excerpt = _fragment(writes[path], {"section": heading})
        sections.setdefault(path, {})[heading] = digest(excerpt.encode())
    return sections


def _publication_origins(raw, locator, publications):
    """Treat ambiguous or edited publication boundaries as inseparable."""
    if not publications:
        return set()
    _, (start, end) = _fragment_and_span(raw, locator)
    inherited = set()
    for origins, sections in publications:
        if not sections:
            inherited.update(origins)
            continue
        for heading, expected in sections.items():
            try:
                excerpt, (left, right) = _fragment_and_span(raw, {"section": heading})
            except (Conflict, Invalid):
                inherited.update(origins)
                break
            if digest(excerpt.encode()) != expected or (start < right and left < end):
                inherited.update(origins)
                break
    return inherited


def read_section(ctx, locator):
    """Return the current fragment. Mixed files require a matching visible binding."""
    with locked(ctx):
        loc = _locator(locator)
        path = loc["path"]
        mixed = path in paths.hidden_documents(ctx)
        if mixed:
            # Never accept a caller-supplied digest alone as permission to read.
            permitted = False
            for entry in paths.visible(ctx).values():
                if path not in entry["paths"]:
                    continue
                row = json.loads(paths.state_read(ctx, entry["file"]))
                saved = row if row.get("kind") == "evidence" else row.get("definition")
                if (saved and _locator(saved) == loc
                        and saved["fragment_sha256"] == locator.get("fragment_sha256")):
                    permitted = True
                    break
            if not permitted:
                raise Invalid("denied")
        try:
            raw = paths._read(ctx, path, False) if mixed else paths.read_bytes(ctx, path)
        except FileNotFoundError as exc:
            raise Conflict("missing_source") from exc
        text = _fragment(raw, loc)
        if "fragment_sha256" in locator and digest(text.encode()) != locator["fragment_sha256"]:
            raise Conflict("changed_fragment")
        return text


def bind(ctx, locator, future=None, previous=None):
    """Enrich a locator inside the writer's lock. Preserve every prior file version."""
    loc = _locator(locator)
    path = loc["path"]
    paths.allowed(ctx, path)
    try:
        raw = future[path] if future and path in future else paths.read_bytes(ctx, path)
    except FileNotFoundError as exc:
        raise Conflict("missing_source") from exc
    text = _fragment(raw, loc)
    version, fragment = digest(raw), digest(text.encode())
    history = []
    if previous:
        if _locator(previous) != loc:
            raise Conflict("id_conflict")
        if previous["fragment_sha256"] != fragment:
            raise Conflict("changed_fragment")
        if previous["sha256"] == version:
            return loc | {k: previous[k] for k in _VERSION}
        history = previous["history"] + [{k: previous[k] for k in _VERSION if k != "history"}]
    return loc | dict(sha256=version, fragment_sha256=fragment, text=text, history=history,
                      read_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))


_VERSION = ("sha256", "fragment_sha256", "text", "history", "read_at")


def append_sections(ctx, additions, *, navigation=None):
    future = {}
    for i, addition in enumerate(additions):
        _fields(addition, "path heading text", "purpose", pointer=f"/additions/{i}")
        if ctx.plan["mapping"].get(addition.get("purpose", "metric")) != addition["path"]:
            raise Invalid("wrong_mapping")
        path = addition["path"]
        paths.allowed(ctx, path, write=True)
        title, text = _text(addition["heading"]), _text(addition["text"])
        if (not path.lower().endswith(".md") or title.splitlines() != [title]
                or title.strip() != title or any(level <= 2 for _, level, _ in _headings(text.splitlines()))):
            raise Invalid("invalid_addition")
        if path not in future:
            try:
                future[path] = paths.read_bytes(ctx, path)
            except FileNotFoundError:
                future[path] = b""
        section = "## " + title
        future[path] += (("\n\n" if future[path] else "") + section + "\n\n" + text + "\n").encode()
        if _fragment(future[path], dict(section=section)) != (section + "\n\n" + text).rstrip("\r\n"):
            raise Conflict("unbound_section")
    link_sections = links.validate(ctx, additions, future)
    if navigation is not None:
        for path, sections in link_sections.items():
            navigation[path] = {
                heading: {"sha256": digest(_fragment(future[path], {"section": heading}).encode()),
                          "paths": sorted(targets)}
                for heading, targets in sections.items()
            }
    return future


def _submitted_locator(obj, pointer, evidence=False):
    try:
        loc = _locator(obj)
        if not evidence and loc != obj:
            raise Invalid("invalid_locator")
    except Invalid as exc:
        raise SchemaError(pointer, "Relative path and either section (Markdown heading) or "
                          "lines [first, last] starting at 1. CSV also accepts path alone.",
                          "invalid_locator") from exc


def _check(row, pointer):
    check = row.get("check")
    _fields(check, "subject method at scope", pointer=pointer + "/check")
    for key in ("subject", "method", "at", "scope"):
        _text(check[key], pointer + "/check/" + key)
    try:
        stamp = datetime.fromisoformat(check["at"])
        if stamp.tzinfo != timezone.utc:
            raise ValueError
    except ValueError as exc:
        raise SchemaError(pointer + "/check/at", "ISO 8601 timestamp in UTC", "invalid_check_time") from exc


def _classification(item, pointer):
    if item.get("level") not in ("stated", "derived", "implemented"):
        raise SchemaError(pointer + "/level", "One of stated, derived, implemented")
    _text(item.get("reasoning"), pointer + "/reasoning")


def _knowledge(row, pointer):
    items = row["knowledge"]
    if not isinstance(items, list) or not items:
        raise SchemaError(pointer, "A nonempty array of knowledge entries")
    # The parent evidence already participates in binding, freshness and access checks.
    allowed = set(row["evidence"])
    for i, item in enumerate(items):
        here = f"{pointer}/{i}"
        _fields(item, "level text reasoning evidence", pointer=here)
        _classification(item, here)
        _text(item["text"], here + "/text")
        refs = _refs(item["evidence"], here + "/evidence", "evidence")
        if not refs or not allowed.issuperset(refs):
            raise SchemaError(here + "/evidence", "One or more evidence IDs from this claim")
        if item["level"] == "implemented" and (
                row["origin"] not in ("code", "observed") or row["verification"] != "verified"
                or row["check"]["scope"] != row["scope"]):
            raise SchemaError(here + "/level", "Implemented requires verified code or observation with a check in the same scope")


def _claim(row, pointer):
    if "value" in row:
        raise SchemaError(pointer + "/value", "Use object with an object ID. "
                          "Literal value is only available in resolve.")
    _fields(row, "id kind subject relation object scope definition evidence origin verification "
            "approval freshness limitations", "explanation check coverage knowledge", pointer=pointer)
    for key in ("subject", "object"):
        _id(row[key], pointer + "/" + key, "object ")
    for key in ("relation", "scope", "explanation"):
        if key in row:
            _text(row[key], pointer + "/" + key)
    _submitted_locator(row["definition"], pointer + "/definition")
    for key, choices in (
        ("approval", ("pending", "not_required")),
        ("origin", ("documented", "code", "observed", "expert", "inferred")),
        ("freshness", ("current", "needs_review", "stale", "unknown")),
        ("verification", ("unchecked", "verified", "refuted")),
    ):
        if row[key] not in choices:
            raise SchemaError(pointer + "/" + key, "One of " + ", ".join(choices), "invalid_" + key)
    if "coverage" in row:
        coverage = row["coverage"]
        _fields(coverage, "unit supports cannot_verify", pointer=pointer + "/coverage")
        for key in ("unit", "supports", "cannot_verify"):
            _text(coverage[key], pointer + "/coverage/" + key)
    if row["verification"] != "unchecked" or "check" in row:
        _check(row, pointer)
    _strings(row["limitations"], pointer + "/limitations")
    if not _refs(row["evidence"], pointer + "/evidence", "evidence") and (
            row["origin"] != "inferred" or not row.get("explanation")
            or not row["limitations"] or row["verification"] != "unchecked"):
        raise SchemaError(pointer + "/evidence", "Supply evidence IDs. With no evidence use inferred, "
                          "unchecked, an explanation and limitations.", "unsupported_hypothesis")
    if "knowledge" in row:
        _knowledge(row, pointer + "/knowledge")


def _parse(row, question, pointer):
    if question:
        _fields(row, "id scope text options impact", pointer=pointer)
        for key in ("scope", "text", "impact"):
            _text(row[key], pointer + "/" + key)
        if not _refs(row["options"], pointer + "/options", "claim"):
            raise SchemaError(pointer + "/options", "At least one claim ID", "missing_options")
        return row | dict(kind="question", status="open")
    if not isinstance(row, dict):
        raise SchemaError(pointer, "A record with a supported kind", "invalid_record")
    if row.get("kind") == "fact":
        return facts.parse_fact(row)
    if row.get("kind") == "object":
        _fields(row, "id kind type name aliases", pointer=pointer)
        _text(row["type"], pointer + "/type")
        _text(row["name"], pointer + "/name")
        _strings(row["aliases"], pointer + "/aliases")
    elif row.get("kind") == "evidence":
        _fields(row, "id kind path", "section lines", pointer=pointer)
        _submitted_locator(row, pointer, evidence=True)
    elif row.get("kind") == "claim":
        _claim(row, pointer)
    elif row.get("kind") == "uncertainty":
        _fields(row, "id kind scope condition evidence alternatives impact missing_proof depends_on",
                pointer=pointer)
        for key in ("scope", "condition", "impact", "missing_proof"):
            _text(row[key], pointer + "/" + key)
        _strings(row["alternatives"], pointer + "/alternatives")
        _refs(row["evidence"], pointer + "/evidence", "evidence")
        if not _refs(row["depends_on"], pointer + "/depends_on", "claim"):
            raise SchemaError(pointer + "/depends_on", "At least one affected claim ID")
        row = dict(row, status="open")
    elif row.get("kind") == "uncertainty_update":
        _fields(row, "id kind scope uncertainty_id previous status evidence text",
                "level reasoning origin check", pointer=pointer)
        for key in ("scope", "text"):
            _text(row[key], pointer + "/" + key)
        for key in ("uncertainty_id", "previous"):
            _id(row[key], pointer + "/" + key)
        if row["status"] not in ("open", "closed"):
            raise SchemaError(pointer + "/status", "open or closed")
        if "level" in row or "reasoning" in row:
            if row["status"] != "closed":
                raise SchemaError(pointer, "Only a closed update can supply level and reasoning")
            _classification(row, pointer)
        if row.get("level") == "implemented":
            if row.get("origin") not in ("code", "observed"):
                raise SchemaError(pointer + "/origin", "Implemented requires code or observed")
            _check(row, pointer)
            if row["check"]["scope"] != row["scope"]:
                raise SchemaError(pointer + "/check/scope", "The same scope as the update")
        elif "origin" in row or "check" in row:
            raise SchemaError(pointer, "Only implemented updates can supply origin and check")
        if not _refs(row["evidence"], pointer + "/evidence", "evidence"):
            raise SchemaError(pointer + "/evidence", "Supply evidence for the update")
    else:
        raise SchemaError(pointer + "/kind", "One of object, evidence, claim, uncertainty, uncertainty_update, fact", "invalid_kind")
    return row.copy()


def _plain(row):
    if row["kind"] == "claim":
        return row | {"definition": _locator(row["definition"])}
    if row["kind"] == "evidence":
        return {k: v for k, v in row.items() if k not in _VERSION}
    return row


def _fact_order(rows):
    new = {name for name, row in rows.items() if row["kind"] == "fact"}
    queue = TopologicalSorter({name: sorted(facts.references(row) & new)
                               for name, row in rows.items() if name in new})
    try:
        return list(queue.static_order())
    except CycleError as exc:
        raise Conflict("changed_fact") from exc


def _validate_fact(ctx, row, lookup, successors, visible):
    if workspace.current(ctx)["v"] < workspace.FORMAT:
        raise Invalid("workspace_upgrade_required")
    scope = row["scope"]
    if scope != ctx.plan["domain"]:
        raise Invalid("fact_scope")

    previous = row["previous"]
    if previous:
        last = lookup(previous)
        if (previous not in visible or last["kind"] != "fact" or last["type"] != row["type"]
                or successors.get(previous, row["id"]) != row["id"]):
            raise Conflict("changed_fact")
        successors[previous] = row["id"]

    # Every reference must remain available, including historical dependencies.
    pending = list(facts.references(row))
    checked = set()
    while pending:
        name = pending.pop()
        if name in checked:
            continue
        checked.add(name)
        other = lookup(name)
        if other.get("scope", scope) != scope:
            raise Invalid("fact_scope")
        pending.extend(facts.references(other) - checked)

    payload = row["payload"]
    if row["type"] == "relation":
        if any(lookup(payload[field])["kind"] not in ("object", "claim") for field in ("from", "to")):
            raise Invalid("invalid_fact")
    else:
        bound = lookup(payload["evidence"])
        if (bound["kind"] != "evidence" or payload["locator"] != _locator(bound)
                or payload["revision"] != bound["fragment_sha256"]
                or payload["observed_at"] != bound["read_at"]):
            raise Invalid("invalid_fact")
        if "destination" in payload:
            path = payload["destination"]
            if path not in ctx.plan["write"] or not paths.covers(ctx.write, path):
                raise Invalid("denied")

    # Alternatives and version history are retained as dependencies. They
    # cannot serve as new proof. A decision is usable only through its actual
    # owner-authored record in this scope.
    pending = list(facts.proof_references(row))
    checked.clear()
    while pending:
        name = pending.pop()
        if name in checked:
            continue
        checked.add(name)
        other = lookup(name)
        if other["kind"] in ("evidence", "decision"):
            return
        pending.extend(facts.proof_references(other) - checked)
    raise Invalid("unsupported_fact")


def prepare(ctx, batch, *, navigation=None):
    """Caller holds the workspace lock. Return writes, registry delta and submitted IDs."""
    if not ctx.full or ctx.state != "write":
        raise Invalid("denied")
    _fields(batch, "run_id plan_id group_id expected additions records questions")
    _id(batch["run_id"], "/run_id")
    _id(batch["group_id"], "/group_id")
    if batch["plan_id"] != ctx.plan_id or batch["expected"] != workspace.revision(ctx):
        raise Conflict("changed_snapshot")
    for key in ("additions", "records", "questions"):
        if not isinstance(batch[key], list):
            raise SchemaError("/" + key, "An array", "invalid_list")
    navigation = {} if navigation is None else navigation
    writes = append_sections(ctx, batch["additions"], navigation=navigation)
    targets = sorted(writes)
    new_sections = {(a["path"], "## " + a["heading"]) for a in batch["additions"]}
    rows = {}
    seen = set()
    registry = paths.registry(ctx)
    visible, _, blocked = paths._view(ctx)
    reserved = {paths.key(k): k for k in registry}
    for field in ("records", "questions"):
        for i, raw in enumerate(batch[field]):
            pointer = f"/{field}/{i}"
            row = _parse(raw, field == "questions", pointer)
            name = _id(row["id"], pointer + "/id")
            key = paths.key(name)
            if key in seen or reserved.get(key, name) != name:
                raise Conflict("id_conflict")
            seen.add(key)
            rows[name] = row
    if not rows and not targets:
        raise Invalid("empty_group")

    existing = {}

    def prior(name):
        if name in registry and name not in existing:
            if name not in visible:
                raise Conflict("unavailable_record")
            existing[name] = json.loads(paths.state_read(ctx, visible[name]["file"]))
        return existing.get(name)

    def ref(name, kind):
        item = rows.get(name) or prior(name)
        if not item or item["kind"] != kind:
            raise Invalid("invalid_reference")
        return item

    def fact_dependency(name):
        if name not in rows and name not in visible:
            raise Invalid("denied")
        return rows.get(name) or prior(name)

    for name, row in rows.items():
        if row["kind"] == "fact" and name in registry and name not in visible:
            raise Invalid("denied")
        old = prior(name)
        if old and (row["kind"] == "fact" or _plain(old) != row):
            raise Conflict("id_conflict")
        if row["kind"] == "evidence":
            row.update(bind(ctx, row, writes, old))
        if row["kind"] == "claim":
            row["definition"] = bind(ctx, row["definition"], writes, old and old["definition"])
            ref(row["subject"], "object")
            ref(row["object"], "object")
            for evidence in row["evidence"]:
                ref(evidence, "evidence")
        if row["kind"] == "question":
            for option in row["options"]:
                if ref(option, "claim")["scope"] != row["scope"]:
                    raise Invalid("option_scope")

    # Only append to the current tip. Registry metadata also covers hidden
    # successors, so a restricted or interrupted view cannot create a fork.
    successors = {v["previous"]: k for k, v in registry.items() if "previous" in v}
    updated = set()
    for name, row in rows.items():
        if row["kind"] not in ("uncertainty", "uncertainty_update"):
            continue
        for eid in row["evidence"]:
            ref(eid, "evidence")
        if row["kind"] == "uncertainty":
            for cid in row["depends_on"]:
                if ref(cid, "claim")["scope"] != row["scope"]:
                    raise Invalid("option_scope")
            continue
        uid, prev = row["uncertainty_id"], row["previous"]
        base = ref(uid, "uncertainty")
        last = base if prev == uid else ref(prev, "uncertainty_update")
        if row["scope"] != base["scope"] or last.get("uncertainty_id", uid) != uid:
            raise Invalid("invalid_reference")
        if (uid in updated or prev == name or (prev != uid and prev not in registry)
                or successors.get(prev, name) != name):
            raise Conflict("changed_uncertainty")
        updated.add(uid)
        if row["status"] == "closed":
            # Different ID alone proves nothing. Require a distinct source and
            # excerpt. The agent still checks whether it answers the actual gap.
            original = set(base["evidence"])
            for cid in base["depends_on"]:
                original.update(ref(cid, "claim")["evidence"])
            before = [ref(e, "evidence") for e in original]
            files = {e["path"] for e in before} | set(ctx.plan["write"])
            hashes = {e["fragment_sha256"] for e in before}
            # Reopening invalidates earlier proof. A later independent check
            # may be in the same external log, but must supply a new fragment.
            cursor = last
            while cursor["kind"] == "uncertainty_update":
                hashes.update(ref(e, "evidence")["fragment_sha256"] for e in cursor["evidence"])
                previous = cursor["previous"]
                cursor = base if previous == uid else ref(previous, "uncertainty_update")
            if not any(e["path"] not in files and e["fragment_sha256"] not in hashes
                       for e in (ref(i, "evidence") for i in row["evidence"])):
                raise Invalid("independent_evidence_required")

    fact_order = _fact_order(rows)
    for name in fact_order:
        if paths.redact(ctx, rows[name], blocked=blocked) != rows[name]:
            raise Invalid("denied")
        _validate_fact(ctx, rows[name], fact_dependency, successors, visible)

    # Recheck previously stored references too. A fresh global revision alone
    # does not guarantee that an old claim still cites the same fragment.
    checked = set()

    def check(name):
        if name in checked:
            return
        checked.add(name)
        row = rows.get(name) or prior(name)
        if not row:
            raise Invalid("invalid_reference")
        kind = row["kind"]
        if kind == "claim":
            if name not in rows:
                bind(ctx, row["definition"], writes, row["definition"])
            for evidence in facts.proof_references(row):
                check(evidence)
        elif kind == "evidence" and name not in rows:
            bind(ctx, row, writes, row)
        elif kind in ("uncertainty", "uncertainty_update"):
            # A stale historical observation must not prevent recording new proof.
            for eid in row["evidence"]:
                check(eid)
        elif kind == "question":
            for name in sorted(facts.references(row)):
                check(name)
        elif kind == "decision":
            for name in [row["rule_id"], *row["evidence"]]:
                check(name)
        elif kind == "fact":
            for name in sorted(facts.proof_references(row)):
                check(name)
    for name in rows:
        check(name)

    # Unattributed names inherit the group's inputs. Existing labels can only
    # grow. Evidence from a generated file inherits its earlier dependencies.
    def sources(path):
        deps = {path} | paths.document_dependencies(ctx).get(path, set())
        for entry in registry.values():
            if path in entry.get("targets", []):
                deps.update(entry["paths"])
        return deps

    inputs = set()
    for row in rows.values():
        if row["kind"] == "evidence":
            inputs.update(sources(row["path"]))
    for name in checked - rows.keys():
        inputs.update(visible[name]["paths"])
    if rows and not inputs:
        files = workspace._files(ctx, ctx.plan, paths.hidden_documents(ctx))
        inputs.update(path for path, version in files.items() if version is not None)
        inputs.update(targets)
        if not inputs:
            raise Invalid("missing_provenance")

    labels = {}
    publications = paths.document_origins(ctx)
    navigation_origins = paths.navigation_sections(ctx)
    for path, sections in navigation.items():
        navigation_origins.setdefault(path, []).extend(paths.link_sections(sections))
    if fact_order:
        for path, headings in publication_sections(writes, batch["additions"]).items():
            publications.setdefault(path, []).append((set(fact_order), headings))

    def dependencies(name):
        return set((labels.get(name) or visible[name])["paths"])

    def register(name, row, file, deps, old):
        if not old:
            try:
                paths.state_read(ctx, file)
            except FileNotFoundError:
                pass
            else:
                raise Conflict("id_conflict")
        label = dict(file=file, paths=sorted(deps),
                     targets=sorted(set(old.get("targets", [])) | set(targets)))
        loc = row if row["kind"] == "evidence" else row.get("definition")
        link_paths = set(old.get("navigation_paths", []))
        if loc and loc["path"] in navigation_origins:
            path = loc["path"]
            raw = writes[path] if path in writes else paths.read_bytes(ctx, path)
            link_paths.update(_publication_origins(raw, loc, navigation_origins[path]))
        if link_paths:
            label["navigation_paths"] = sorted(link_paths)
        origins = set(old.get("origins", []))
        if loc and loc["path"] in publications:
            path = loc["path"]
            raw = writes[path] if path in writes else paths.read_bytes(ctx, path)
            origins.update(_publication_origins(raw, loc, publications[path]))
        if origins:
            label["origins"] = sorted(origins)
        labels[name] = label
        writes[f"{paths.STATE}/{file}"] = canonical(row)
        return label

    for kind in ("object", "evidence", "claim", "question", "uncertainty", "uncertainty_update"):
        for name, row in rows.items():
            if row["kind"] != kind:
                continue
            old = visible.get(name, {})
            deps = set(old.get("paths", []))
            if old:
                # Rebinding preserves the exact previous fragment and provenance.
                pass
            elif kind == "evidence":
                deps.update(sources(row["path"]))
                if row["path"] in targets:
                    deps.update(inputs)
            elif kind == "object":
                deps.update(inputs)
            elif kind == "claim":
                path = row["definition"]["path"]
                deps.add(path)
                if (path, row["definition"].get("section")) not in new_sections:
                    deps.update(sources(path))
                for link in facts.references(row):
                    deps.update(dependencies(link))
                if not row["evidence"]:
                    deps.update(inputs)
            elif kind in ("uncertainty", "uncertainty_update", "question"):
                for link in facts.references(row):
                    deps.update(dependencies(link))
            folder = "decisions" if kind == "question" else "records"
            label = register(name, row, f"{folder}/{name}.json", deps, old)
            if kind == "uncertainty":
                label["guards"] = row["depends_on"]
            elif kind == "uncertainty_update":
                prev = row["previous"]
                previous = rows.get(prev) or prior(prev)
                label.update(previous=prev, guards=[prev] if previous["status"] == "closed" else [])
    for name in fact_order:
        row = rows[name]
        deps = set()
        for link in facts.references(row):
            deps.update(dependencies(link))
        label = register(name, row, f"records/{name}.json", deps, {})
        label["kind"] = "fact"
        if row["previous"]:
            label["previous"] = row["previous"]
    return writes, labels, list(rows)


def validate(ctx, batch):
    with locked(ctx):
        writes, _, ids = prepare(ctx, batch)
        return {"targets": sorted(p for p in writes if not p.startswith(paths.STATE + "/")), "ids": ids}
