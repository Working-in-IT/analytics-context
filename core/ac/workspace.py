"""Plan approval and authorized workspace snapshots."""
from datetime import datetime, timedelta
import json
import uuid

from . import paths
from .paths import (Invalid, Conflict, canonical, covers, digest, identifier, locked,
                    state_files, state_read, state_write)


def _fields(obj, required):
    if not isinstance(obj, dict) or set(obj) != set(required.split()):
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


def current(ctx):
    with locked(ctx):
        try:
            data = json.loads(state_read(ctx, "workspace.json"))
            version = data.get("v") if isinstance(data, dict) else None
            if type(version) is not int or version not in (1, 2):
                raise Invalid("unknown_version")
            _fields(data, "v workspace_id plan_id plan" + (" approval_run" if version == 2 else ""))
            if version == 2:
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
        for path, kind in paths.walk(ctx, grant.removesuffix("/")):
            if grant.endswith("/") or kind == "file":
                result[path] = kind
            else:
                raise Invalid("expected_file")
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
    return digest(canonical({"plan_id": ctx.plan_id, "files": files, "state": versions,
                             "visibility": paths.registry(ctx), "pending": pending}))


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


def _previous(ctx):
    if ctx.state == "none":
        if any(paths.key(name) == paths.STATE for name in paths.root_names(ctx)):
            raise Invalid("denied")
        return None
    try:
        with paths.parent(ctx, "workspace.json", internal=True) as (fd, name):
            paths._stat(fd, name)
    except FileNotFoundError:
        return None
    with locked(ctx):
        previous = current(ctx)
        if not ctx.full:
            raise Invalid("denied")
        return previous


def _preview(ctx, plan, previous):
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
                read_directories=sorted(p for p in plan["read"] if p.endswith("/")))
    binding = dict(v=1, root=paths.root_identity(ctx), preview=view,
                   workspace_id=previous["workspace_id"] if previous else None,
                   approval_run=previous.get("approval_run") if previous else None)
    return dict(view, fingerprint=digest(canonical(binding)))


def preview_plan(ctx, request):
    _fields(request, "plan")
    _plan(request["plan"])
    return _preview(ctx, request["plan"], _previous(ctx))


def approve(ctx, request):
    _fields(request, "run_id plan fingerprint confirmation")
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
    if (ctx.state != "write"
            or any(not covers(ctx.read, p) or not covers(ctx.share, p) for p in plan["read"])
            or any(not covers(ctx.write, p) for p in plan["write"])):
        raise Invalid("denied")
    # Check before bootstrapping the lock, then again under the exclusive lock.
    previous = _previous(ctx)
    if not previous:
        if fingerprint != _preview(ctx, plan, None)["fingerprint"]:
            raise Conflict("changed_preview")
        _names(ctx, plan["read"])
        for target in plan["write"]:
            try:
                with paths.parent(ctx, target) as (fd, name):
                    paths._stat(fd, name)
            except FileNotFoundError:
                pass
    with locked(ctx, write=True, setup=True):
        previous = _previous(ctx)
        view = _preview(ctx, plan, previous)
        pid = view["plan_id"]
        path = f"runs/{run}/approval.json"
        receipt = dict(plan_id=pid, confirmation=consent, fingerprint=fingerprint)
        try:
            old = json.loads(state_read(ctx, path))
        except FileNotFoundError:
            old = None
        # Only an exact retry of an already committed approval may skip the new
        # base fingerprint. It returns the snapshot without installing any plan.
        if old is not None and previous:
            if previous["plan_id"] != pid or previous.get("approval_run") != run:
                raise Conflict("obsolete_approval")
            if old != dict(receipt, previous_plan_id=old.get("previous_plan_id")):
                raise Conflict("changed_approval")
            return {"plan_id": pid, "revision": revision(ctx)}
        if fingerprint != view["fingerprint"]:
            raise Conflict("changed_preview")
        _files(ctx, plan, set())
        _immutable(ctx, path, dict(receipt, previous_plan_id=view["previous_plan_id"]))
        _immutable(ctx, f"plans/{pid}.json", plan)
        # Each run owns one immutable approval receipt. Returning to the same
        # plan therefore never restores a previously shown base fingerprint.
        wid = previous["workspace_id"] if previous else uuid.uuid4().hex
        state_write(ctx, "workspace.json", canonical(
            {"v": 2, "workspace_id": wid, "plan_id": pid, "plan": plan, "approval_run": run}))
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
