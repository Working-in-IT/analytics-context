"""Plan approval and authorized workspace snapshots."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import json
import uuid

from . import paths
from .paths import (Invalid, Conflict, canonical, covers, digest, identifier, locked,
                    state_files, state_read, state_write)


FORMAT = 3


def _fields(obj, required, *, optional=""):
    required = set(required.split())
    if not isinstance(obj, dict) or not required <= obj.keys() <= required | set(optional.split()):
        raise Invalid("invalid_fields")


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise Invalid("invalid_text")


def confirmation(value):
    _fields(value, "actor at text")
    for field in value.values():
        _text(field)
    try:
        stamp = datetime.fromisoformat(value["at"])
    except ValueError as exc:
        raise Invalid("invalid_time") from exc
    if stamp.utcoffset() != timedelta(0):
        raise Invalid("invalid_time")


def _plan(plan):
    _fields(plan, "domain mode read write state retain_displaced mapping actions scope")
    _text(plan["domain"])
    _text(plan["scope"])
    if (plan["mode"] != "local" or plan["state"] != "write"
            or type(plan["retain_displaced"]) is not bool):
        raise Invalid("invalid_plan")
    read = paths.rules(plan["read"])
    write = paths.rules(plan["write"])
    mapping = plan["mapping"]
    if (not isinstance(mapping, dict) or not mapping or set(mapping.values()) != set(write)
            or any(not isinstance(k, str) or not k.strip() for k in mapping)):
        raise Invalid("invalid_mapping")
    seen = set()
    for target in write:
        names = paths.parts(target)
        key = paths.key(target)
        if paths.key(names[0]) == "inputs" or key in seen or not covers(read, target):
            raise Invalid("invalid_target")
        seen.add(key)
    actions = plan["actions"]
    if (not isinstance(actions, list)
            or any(a not in ("append", "create", "resolve", "recover", "rebuild") for a in actions)
            or len(set(actions)) != len(actions)):
        raise Invalid("invalid_action")


def _source_map(request):
    if "source_map" not in request:
        return None
    entries = request["source_map"]
    if not isinstance(entries, list):
        raise Invalid("invalid_source_map")
    seen = set()
    for row in entries:
        _fields(row, "id kind access", optional="path locator owner priority depth targets")
        name = paths.key(identifier(row["id"]))
        if name in seen or row["access"] not in ("available", "metadata-only", "denied", "unverified"):
            raise Invalid("invalid_source_map")
        seen.add(name)
        if ("path" in row) == ("locator" in row):
            raise Invalid("invalid_source_map")
        if "path" in row:
            paths.rules([row["path"]])
        for field in ("kind", "locator", "owner", "priority", "depth"):
            if field in row:
                _text(row[field])
        for target in paths.rules(row.get("targets", [])):
            paths.parts(target)
    return entries


def _check_source_scope(source_map, grants):
    for row in source_map or []:
        if row["access"] not in ("denied", "metadata-only") or "path" not in row:
            continue
        restricted = paths.key(row["path"].removesuffix("/"))
        for grant in grants:
            grant = paths.key(grant)
            if (grant.removesuffix("/") == restricted or grant.startswith(restricted + "/")
                    or (grant.endswith("/") and restricted.startswith(grant))):
                raise Invalid("denied")


def current(ctx):
    with locked(ctx):
        try:
            data = json.loads(state_read(ctx, "workspace.json"))
            version = data.get("v") if isinstance(data, dict) else None
            if type(version) is not int or version not in (1, 2, FORMAT):
                raise Invalid("unknown_version")
            _fields(data, "v workspace_id plan_id plan" + (" approval_run" if version >= 2 else ""))
            if version >= 2:
                identifier(data["approval_run"])
            identifier(data["workspace_id"])
            _plan(data["plan"])
            pid = digest(canonical(data["plan"]))
            if pid != data["plan_id"] or state_read(ctx, f"plans/{pid}.json") != canonical(data["plan"]):
                raise Conflict("changed_plan")
            return data
        except FileNotFoundError as exc:
            raise Invalid("missing_workspace") from exc


def _intersection(*groups):
    return sorted({p for group in groups for p in group if all(covers(g, p) for g in groups)})


def _names(ctx, grants):
    result = {}
    for grant in grants:
        if grant.endswith("/"):
            result.update(paths.walk(ctx, grant[:-1]))
            continue
        try:
            with paths.parent(ctx, grant) as (fd, name):
                paths._stat(fd, name)
        except FileNotFoundError:
            continue
        result[grant] = "file"
    return result


def _files(ctx, plan, blocked):
    names = _names(ctx, _intersection(ctx.read, ctx.share, plan["read"]))
    files = {}
    for path in sorted(set(names) | set(plan["write"])):
        if path in blocked or not paths.readable(ctx, path, plan):
            continue
        if names.get(path) == "directory":
            if path in plan["write"]:
                raise Invalid("expected_file")
            continue
        try:
            files[path] = digest(paths._read(ctx, path, False))
        except FileNotFoundError:
            if path not in plan["write"]:
                raise Conflict("changed_snapshot")
            files[path] = None
    return files


def _revision(ctx, files):
    _, _, pending = paths.quarantine(ctx)
    versions = {}
    for folder in ("records", "decisions"):
        for path in state_files(ctx, folder):
            if path.endswith(".json"):
                versions[path] = digest(state_read(ctx, path))
    marker = current(ctx)
    snapshot = {"plan_id": marker["plan_id"], "files": files, "state": versions,
                "visibility": paths.registry(ctx), "pending": pending}
    # Keep v1 and v2 revisions compatible with existing clients and journals.
    if marker["v"] >= FORMAT:
        snapshot["workspace_format"] = marker["v"]
    return digest(canonical(snapshot))


def revision(ctx):
    with locked(ctx):
        if not ctx.full:
            raise Invalid("denied")
        return _revision(ctx, _files(ctx, ctx.plan, paths.hidden_documents(ctx)))


def _immutable(ctx, path, obj):
    raw = canonical(obj)
    try:
        old = state_read(ctx, path)
    except FileNotFoundError:
        state_write(ctx, path, raw)
        return False
    if old != raw:
        raise Conflict("changed_approval")
    return True


@contextmanager
def _previous(ctx):
    """Keep the marker and any migration base revision in one locked snapshot."""
    if ctx.state == "none":
        if any(paths.key(name) == paths.STATE for name in paths.root_names(ctx)):
            raise Invalid("denied")
    else:
        try:
            with paths.parent(ctx, "workspace.json", internal=True) as (fd, name):
                paths._stat(fd, name)
        except FileNotFoundError:
            pass
        else:
            with locked(ctx):
                previous = current(ctx)
                if not ctx.full:
                    raise Invalid("denied")
                yield previous
            return
    yield None


def _preview(ctx, plan, previous, source_map):
    old = previous["plan"] if previous else {}
    changes = {}
    for field, after in sorted(plan.items()):
        before = old.get(field)
        if before == after:
            continue
        delta = {"before": before, "after": after}
        if isinstance(after, list):
            delta.update(added=sorted(set(after) - set(before or [])),
                         removed=sorted(set(before or []) - set(after)))
        changes[field] = delta
    view = dict(plan=plan, plan_id=digest(canonical(plan)), changes=changes,
                previous_plan_id=previous["plan_id"] if previous else None,
                read_files=sorted(p for p in plan["read"] if not p.endswith("/")),
                read_directories=sorted(p for p in plan["read"] if p.endswith("/")),
                workspace_format=FORMAT)
    if source_map is not None:
        view["source_map"] = source_map
    if previous and previous["v"] < FORMAT:
        # A migration binds the legacy revision and would read the old plan.
        _check_source_scope(source_map, old["read"])
        view["migration"] = dict(
            notice="Approval activates the new workspace format.",
            from_format=previous["v"], to_format=FORMAT, base_revision=revision(ctx),
            reader_compatibility="Upgrade all clients before approval. Older clients reject format 3.",
            rollback="Close all clients and back up the entire workspace before approval. "
                     "To roll back, restore that closed backup to a separate directory.",
        )
    binding = dict(v=1, root=paths.root_identity(ctx), preview=view,
                   workspace_id=previous["workspace_id"] if previous else None,
                   approval_run=previous.get("approval_run") if previous else None)
    return dict(view, fingerprint=digest(canonical(binding)))


def preview_plan(ctx, request):
    _fields(request, "plan", optional="source_map")
    plan = request["plan"]
    _plan(plan)
    source_map = _source_map(request)
    _check_source_scope(source_map, plan["read"])
    with _previous(ctx) as previous:
        return _preview(ctx, plan, previous, source_map)


def approve(ctx, request):
    _fields(request, "run_id plan fingerprint confirmation", optional="source_map")
    run = identifier(request["run_id"])
    consent = request["confirmation"]
    _fields(consent, "actor at text confirmed")
    if consent["confirmed"] is not True:
        raise Invalid("missing_confirmation")
    confirmation({k: consent[k] for k in ("actor", "at", "text")})
    fingerprint = request["fingerprint"]
    _text(fingerprint)
    plan = request["plan"]
    _plan(plan)
    source_map = _source_map(request)
    _check_source_scope(source_map, plan["read"])
    if (ctx.state != "write"
            or any(not covers(ctx.read, p) or not covers(ctx.share, p) for p in plan["read"])
            or any(not covers(ctx.write, p) for p in plan["write"])):
        raise Invalid("denied")
    # Check before bootstrapping the lock, then again under the exclusive lock.
    with _previous(ctx) as previous:
        if not previous:
            if fingerprint != _preview(ctx, plan, None, source_map)["fingerprint"]:
                raise Conflict("changed_preview")
            _names(ctx, plan["read"])
            for target in plan["write"]:
                try:
                    with paths.parent(ctx, target) as (fd, name):
                        paths._stat(fd, name)
                except FileNotFoundError:
                    pass
    with locked(ctx, write=True, setup=True), _previous(ctx) as previous:
        pid = digest(canonical(plan))
        path = f"runs/{run}/approval.json"
        receipt = dict(plan_id=pid, confirmation=consent, fingerprint=fingerprint)
        if source_map is not None:
            receipt["source_map"] = source_map
        try:
            old = json.loads(state_read(ctx, path))
        except FileNotFoundError:
            old = None
        # Replaying the active approval returns a result even for a legacy
        # marker. Only a fresh preview and approval can activate format 3.
        if previous and previous.get("approval_run") == run:
            if (previous["plan_id"] != pid or not isinstance(old, dict)
                    or old.get("source_map") != source_map
                    or any(old.get(key) != value for key, value in receipt.items())):
                raise Conflict("changed_approval")
            return {"plan_id": pid, "revision": revision(ctx)}
        view = _preview(ctx, plan, previous, source_map)
        if fingerprint != view["fingerprint"]:
            raise Conflict("changed_preview")
        receipt.update(previous_plan_id=view["previous_plan_id"], workspace_format=FORMAT)
        if "migration" in view:
            if paths.quarantine(ctx)[2]:
                raise Conflict("unfinished_group")
            receipt["migration"] = view["migration"]
        # A receipt from before activation can only be reused if the approval
        # and its base still match. Any other existing receipt owns this run ID.
        if old is not None and old != receipt:
            raise Conflict("changed_approval")
        _files(ctx, plan, set())
        _immutable(ctx, path, receipt)
        _immutable(ctx, f"plans/{pid}.json", plan)
        # Each run owns one immutable approval receipt. Returning to the same
        # plan therefore never restores a previously shown base fingerprint.
        wid = previous["workspace_id"] if previous else uuid.uuid4().hex
        state_write(ctx, "workspace.json", canonical(
            {"v": FORMAT, "workspace_id": wid, "plan_id": pid, "plan": plan, "approval_run": run}))
        return {"plan_id": pid, "revision": revision(ctx)}


def inspect(ctx, request):
    _fields(request, "view")
    if request["view"] == "metadata":
        grants = _intersection(ctx.metadata, ctx.share)
        if ctx.state == "none" and paths.STATE in paths.root_names(ctx):
            raise Invalid("denied")
        configured = False
        if ctx.state != "none":
            try:
                with paths.parent(ctx, "workspace.json", internal=True):
                    configured = True
            except FileNotFoundError:
                pass
        if not configured:
            names = _names(ctx, grants)
        else:
            with locked(ctx):
                names = _names(ctx, _intersection(grants, ctx.plan["read"]))
                for path in paths.hidden_documents(ctx):
                    names.pop(path, None)
        return {"files": [{"path": p, "type": k} for p, k in sorted(names.items())]}
    if request["view"] != "current":
        raise Invalid("invalid_view")
    with locked(ctx):
        files = _files(ctx, ctx.plan, paths.hidden_documents(ctx))
        result = {"files": [{"path": p, "sha256": h} for p, h in files.items() if h is not None],
                  "records": [], "questions": []}
        if ctx.full:
            result.update(plan_id=ctx.plan_id, revision=_revision(ctx, files))
        from .index import projection
        for row in projection(ctx).values():
            result["questions" if row["kind"] == "question" else "records"].append(row)
        return paths.redact(ctx, result)
