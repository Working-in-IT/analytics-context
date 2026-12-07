"""One durable intent per group. Physical file pairs determine progress after a crash."""
import json
import uuid

from . import facts, paths, publish, records, workspace
from .paths import Conflict, Invalid, canonical, digest, identifier, locked
from .publish import PREFIX, snapshot


def _key(request):
    return f"runs/{identifier(request.get('run_id'))}/{identifier(request.get('group_id'))}/journal.json"


def _access(ctx):
    return {k: getattr(ctx, k) for k in ("recipient", "state", "metadata", "read", "share", "write")}


def _save(ctx, group):
    body = {k: v for k, v in group.items() if k != "checksum"}
    group["checksum"] = digest(canonical(body))
    paths.state_write(ctx, _key(group), canonical(group))


def check_journal(ctx, path, group):
    """Called by quarantine even on reads. A retained inode can still be edited."""
    body = {k: v for k, v in group.items() if k != "checksum"}
    if _key(group) != path or digest(canonical(body)) != group.get("checksum"):
        raise Conflict("damaged_journal")
    if group["state"] not in ("committed", "reconciled"):
        return False
    # A copied workspace has new inode numbers. Only in-flight exchange needs
    # physical identity. A restricted reader cannot open historical payloads.
    plan = ctx.plan
    restricted = not all(paths.readable(ctx, p, plan) for p in group["read_scope"])
    content = ("size", "modified" if restricted else "sha")
    for t in group["targets"]:
        expected = t.get("accepted_copy", t["before"])
        actual = snapshot(ctx, t["slot"], metadata_only=restricted)
        if actual is None or expected is None:
            if actual != expected:
                return True
        else:
            # POSIX owners/modes and NTFS security descriptors are incomparable.
            # A transferred closed journal still has to match content (or metadata
            # for restricted readers, who cannot be granted historical payloads).
            win = "windows_acl" in expected
            local = ("mode", "windows_acl") if win else ("mode", "uid", "gid")
            keys = content + local if win == ("windows_acl" in actual) else content
            if any(actual[k] != expected[k] for k in keys):
                return True
    return False


def _load(ctx, request):
    path = _key(request)
    try:
        group = json.loads(paths.state_read(ctx, path))
    except FileNotFoundError:
        return None, False
    return group, check_journal(ctx, path, group)


def _navigation_sources(navigation, labels):
    sources = {path for sections in navigation.values() for section in sections.values()
               for path in section["paths"]}
    sources.update(path for label in labels.values() for path in label.get("navigation_paths", []))
    return sources


def _authorize(ctx, group, *, inspect=False):
    plan = ctx.plan
    if not ctx.full or group["workspace_id"] != workspace.current(ctx)["workspace_id"]:
        raise Invalid("denied")
    if not all(paths.readable(ctx, p, plan) for p in group["read_scope"]):
        raise Invalid("denied")
    if group["operation"] == "resolve" and "resolve" not in plan["actions"]:
        raise Invalid("denied")
    if any(not paths.readable(ctx, p, plan) for p in group["read_scope"]):
        raise Invalid("denied")
    for p in group["dependencies"]:
        if not p.startswith(PREFIX) and not paths.readable(ctx, p, plan):
            raise Invalid("denied")
    linked = _navigation_sources(group.get("navigation", {}), group["labels"])
    if linked:
        _, _, hidden = paths._view(ctx, recovering=_key(group), recovering_ids=group["ids"])
        if not linked.isdisjoint(hidden):
            raise Invalid("denied")
    for path in group.get("fact_destinations", []):
        if (path not in plan["write"] or not paths.readable(ctx, path, plan)
                or not inspect and not paths.covers(ctx.write, path)):
            raise Invalid("denied")
    for t in group["targets"]:
        p = t["path"]
        if p.startswith(PREFIX):
            continue
        action = "append" if t["before"] else "create"
        if (not paths.readable(ctx, p, plan) or p not in plan["write"]
                or not inspect and (not paths.covers(ctx.write, p) or action not in plan["actions"]
                                    or action == "append" and not plan["retain_displaced"])):
            raise Invalid("denied")


def _fact_ids(group):
    return {name for name, label in group["labels"].items() if label.get("kind") == "fact"}


def _authorize_fact_replay(ctx, group, late):
    typed = _fact_ids(group)
    if not typed and not group.get("origins"):
        return
    committed = group["state"] == "committed" and not late
    try:
        # Even initially visible premises can later acquire a private guard. For a
        # pending group, disregard only its own target quarantine during this
        # authorization check. Its incomplete records remain quarantined.
        if committed:
            visible = paths.visible(ctx)
        else:
            visible, _, _ = paths._view(ctx, recovering=_key(group), recovering_ids=group["ids"],
                                        authority=group.get("dependency_authority"))
    except Conflict as exc:
        raise Conflict("inspect_conflict") from exc
    service_files = {PREFIX + label["file"] for label in visible.values()}
    dependencies = {p for p in group["dependencies"] if p.startswith(PREFIX)}
    if dependencies - service_files or (committed and typed - visible.keys()):
        raise Invalid("denied")


def _sha(version):
    return version and version["sha"]


def _dependencies(ctx, writes, labels):
    grants = {p for entry in labels.values() for p in entry["paths"]}
    if not grants:
        grants.update(ctx.plan["read"])
    files = {p for p in grants if not p.endswith("/")}
    for directory in (p for p in grants if p.endswith("/")):
        files.update(p for p, kind in paths.walk(ctx, directory[:-1]) if kind == "file")
    for p in files:
        paths.allowed(ctx, p)
    # Attach whole-document ancestry to copy outputs when the proposal
    # does not identify a narrower derivation for its Markdown text.
    publications = paths.document_origins(ctx)
    origins = set()
    if any(not target.startswith(PREFIX) for target in writes):
        origins.update(name for p in files for parents, _ in publications.get(p, []) for name in parents)
    for label in labels.values():
        origins.update(label.get("origins", []))
    origins.difference_update(labels)

    # Pin transitive service records and keep enough checked topology to
    # authorize inspection if a damaged dependency cannot be parsed later.
    prior, rows, _ = paths._view(ctx)
    authority = {}
    pending = set(origins)
    for p, data in writes.items():
        if p.startswith(PREFIX):
            pending.update(facts.references(json.loads(data)))
    while pending:
        name = pending.pop()
        if name in labels:
            continue
        if name not in prior:
            raise Invalid("denied")
        path = PREFIX + prior[name]["file"]
        if path in authority:
            continue
        row = rows[name]
        refs = facts.references(row) | set(prior[name].get("origins", []))
        view = dict(id=name, kind="object")
        if row["kind"] == "decision":
            view.update(kind="decision", rule_id=row["rule_id"])
        elif row["kind"] == "claim" and "applies_to" in row:
            view.update(kind="claim", applies_to=row["applies_to"])
        saved = dict(row=view, references=sorted(refs))
        if row["kind"] == "fact":
            saved["fact_visibility"] = paths.fact_visibility(row)
        authority[path] = saved
        files.add(path)
        pending.update(refs)
    deps = {p: _sha(snapshot(ctx, p)) for p in sorted(files)}
    return deps, sorted(origins), {p: dict(view, sha256=deps[p]) for p, view in authority.items()}


def _observations(ctx, group):
    pairs = []
    for t in group["targets"]:
        pair = dict(actual=snapshot(ctx, t["path"]), saved=snapshot(ctx, t["slot"]))
        if "staging" in t:
            pair["staged"] = snapshot(ctx, t["staging"])
        pairs.append(pair)
    return pairs, {p: snapshot(ctx, p) for p in group["dependencies"]}


def _verify(ctx, group):
    pairs, deps = _observations(ctx, group)
    remaining = []
    for t, pair in zip(group["targets"], pairs):
        actual, saved = pair["actual"], pair["saved"]
        if actual == t["planned"] and saved == t["before"] and pair.get("staged") is None:
            deps.pop(t["path"], None)
            continue
        if "staging" in t:
            # The displaced object can be parked before the second exclusive
            # rename. Its verified bytes stand in for the temporarily absent path.
            parked = actual is None and saved == t["before"]
            ready = pair["staged"] == t["planned"] and (
                parked or actual == t["before"] and saved is None)
            if parked:
                deps.pop(t["path"], None)
        else:
            ready = actual == t["before"] and saved == t["planned"]
        if not ready or t["id"] in group["completed"]:
            raise Conflict("inspect_conflict")
        remaining.append(t)
    if any(_sha(v) != group["dependencies"][p] for p, v in deps.items()):
        raise Conflict("changed_dependency")
    return remaining


def _labels(ctx, group):
    registry = paths.registry(ctx)
    for name, label in group["labels"].items():
        if registry.get(name) not in (group["prior"].get(name), label):
            raise Conflict("changed_registry")
    merged = registry | group["labels"]
    if merged != registry:
        paths.state_write(ctx, "visibility.json", canonical(merged))


def _receipt(ctx, group, state):
    return dict(group_id=group["group_id"], state=state, ids=group["ids"],
                revision=workspace.revision(ctx))


def _resume(ctx, group):
    if group["state"] != "prepared" or group["plan_id"] != ctx.plan_id:
        raise Conflict("inspect_conflict")
    try:
        _labels(ctx, group)
        while remaining := _verify(ctx, group):
            target = remaining[0]
            publish.install(ctx, target)
            group["completed"].append(target["id"])
            _verify(ctx, group)
            _save(ctx, group)
    except (Invalid, Conflict, OSError) as exc:
        if paths.WINDOWS and isinstance(exc, OSError):
            # A sharing violation can interrupt either exclusive rename. Leave
            # the durable intent resumable. Resume always verifies both objects.
            raise Conflict("inspect_conflict") from exc
        group["state"] = "conflict"
        _save(ctx, group)
        raise Conflict("inspect_conflict") from exc
    group["state"] = "committed"
    _save(ctx, group)
    return _receipt(ctx, group, "committed")


def apply(ctx, batch):
    if "question_id" in batch:
        raise Invalid("invalid_apply")
    return commit_group(ctx, batch, records.prepare)


def commit_group(ctx, request, prepare):
    with locked(ctx, write=True):
        if not ctx.full:
            raise Invalid("denied")
        operation = "resolve" if "question_id" in request else "apply"
        if operation == "resolve" and "resolve" not in ctx.plan["actions"]:
            raise Invalid("denied")
        # Check caller-specified targets before looking up the key. A denied
        # caller must receive the same result for existing and absent groups.
        requested = ([ctx.plan["mapping"].get("metric")] if operation == "resolve"
                     else [a.get("path") for a in request.get("additions", [])])
        if any(p not in ctx.plan["write"] or not paths.covers(ctx.write, p) for p in requested):
            raise Invalid("denied")
        group, late = _load(ctx, request)
        body = digest(canonical(request))
        if group:
            _authorize(ctx, group)
            _authorize_fact_replay(ctx, group, late)
            if (late or group["state"] != "committed" or group["body"] != body
                    or group["operation"] != operation or group["plan_id"] != ctx.plan_id):
                raise Conflict("different_or_unfinished_group")
            return _receipt(ctx, group, "unchanged")
        expected = request.get("expected")
        if request.get("plan_id") != ctx.plan_id or expected != workspace.revision(ctx):
            raise Conflict("changed_snapshot")
        navigation = {}
        if operation == "apply":
            writes, labels, ids = prepare(ctx, request, navigation=navigation)
        else:
            writes, labels, ids = prepare(ctx, request)
        labels = {name: dict(label, sha256=digest(writes[PREFIX + label["file"]]))
                  for name, label in labels.items()}
        blocked, targets, pending = paths.quarantine(ctx)
        for journal in pending:
            other = json.loads(paths.state_read(ctx, journal))
            if set(writes).intersection(other["dependencies"]):
                raise Conflict("overlapping_group")
        if blocked.intersection(ids) or targets.intersection(writes):
            raise Conflict("overlapping_group")
        for p in writes:
            if not p.startswith(PREFIX):
                paths.allowed(ctx, p, write=True)
        deps, origins, authority = _dependencies(ctx, writes, labels)
        document_dependencies = sorted(deps)
        linked = _navigation_sources(navigation, labels)
        for path in sorted(linked.difference(deps)):
            paths.allowed(ctx, path)
            deps[path] = _sha(snapshot(ctx, path))
        fact_rows = [json.loads(writes[PREFIX + label["file"]]) for label in labels.values()
                     if label.get("kind") == "fact"]
        destinations = sorted({row["payload"]["destination"] for row in fact_rows
                               if "destination" in row["payload"]})
        publish.probe(ctx)
        folder = PREFIX + _key(request).rsplit("/", 1)[0] + "/" + uuid.uuid4().hex
        staged = []
        for i, (p, data) in enumerate(writes.items()):
            target = publish.stage(ctx, p, f"{folder}/saved-{i}", data)
            if _sha(target["planned"]) != digest(data):
                raise Conflict("changed_stage")
            staged.append(dict(target, id=f"target-{i}"))
        registry = paths.registry(ctx)
        group = dict(run_id=request["run_id"], group_id=request["group_id"],
                     workspace_id=workspace.current(ctx)["workspace_id"], plan_id=ctx.plan_id,
                     operation=operation, access=_access(ctx), read_scope=ctx.plan["read"], body=body, dependencies=deps,
                     ids=ids, labels=labels, prior={i: registry.get(i) for i in labels},
                     targets=staged, completed=[], state="prepared")
        if navigation:
            group["navigation"] = navigation
        if linked:
            group["document_dependencies"] = document_dependencies
        if fact_rows or origins:
            group.update(origins=origins, dependency_authority=authority, fact_destinations=destinations,
                         sections=records.publication_sections(writes, request.get("additions", [])))
        _authorize(ctx, group)
        if expected != workspace.revision(ctx):
            raise Conflict("changed_snapshot")
        _verify(ctx, group)
        _save(ctx, group)
        return _resume(ctx, group)


def _report(ctx, group, copy_id=None):
    pairs, deps = _observations(ctx, group)
    token = digest(canonical([group, ctx.plan_id, _access(ctx), pairs, deps]))
    result = dict(state="conflict", observed=token, affected=group["ids"], targets=[],
                  dependencies=[dict(path=p, before=group["dependencies"][p], actual=_sha(v))
                                for p, v in deps.items()],
                  next="Save the versions you need, compare all targets and confirm the current state. "
                       "Apply any missing changes in a new group.")
    for i, (t, pair) in enumerate(zip(group["targets"], pairs)):
        saved, actual = pair["saved"], pair["actual"]
        published = actual == t["planned"]
        row = dict(id=t["id"], path=t["path"], before=_sha(t["before"]),
                   planned=_sha(t["planned"]), actual=_sha(actual),
                   displaced=_sha(saved) if saved != t["planned"] else None,
                   difference="Published" if published else "Check the current version")
        if saved:
            row["copy_id"] = f"saved-{i}"
            row["saved"] = _sha(saved)
            if copy_id == row["copy_id"]:
                raw = paths.state_read(ctx, t["slot"].removeprefix(PREFIX))
                if digest(raw) != _sha(saved):
                    raise Conflict("changed_copy")
                result["text"] = raw.decode()
        result["targets"].append(row)
    if copy_id is not None and "text" not in result:
        raise Invalid("denied")
    return result, pairs


def _intact(ctx, group, pairs):
    # Release the group only as a whole. A changed document can still contain
    # every approved fragment, but an absent or edited service record is unsafe.
    for t, pair in zip(group["targets"], pairs):
        if t["path"].startswith(PREFIX) and _sha(pair["actual"]) != _sha(t["planned"]):
            return False
    files = {PREFIX + label["file"] for label in group["labels"].values()}
    files.update(p for p in group["dependencies"] if p.startswith(PREFIX))
    typed = bool(_fact_ids(group) or group.get("origins"))
    try:
        for p in files:
            raw = paths.state_read(ctx, p.removeprefix(PREFIX))
            if typed and p in group["dependencies"] and digest(raw) != group["dependencies"][p]:
                return False
            row = json.loads(raw)
            loc = row if row["kind"] == "evidence" else row.get("definition")
            if loc:
                text = records._fragment(paths._read(ctx, loc["path"], False), loc)
                if digest(text.encode()) != loc["fragment_sha256"]:
                    return False
    except (OSError, KeyError, ValueError, Conflict):
        return False
    return True


def recover(ctx, request):
    action = request.get("action", "resume")
    fields = {"run_id", "group_id", "plan_id"}
    if action == "inspect-conflict":
        fields.add("action")
        if "copy_id" in request:
            identifier(request["copy_id"])
            fields.add("copy_id")
    elif action == "reconcile":
        fields.update(("action", "observed", "accept_current", "confirmation"))
    elif action != "resume":
        raise Invalid("unknown_action")
    if set(request) != fields:
        raise Invalid("invalid_request")
    inspect = action == "inspect-conflict"
    with locked(ctx, write=not inspect):
        if not ctx.full or "recover" not in ctx.plan["actions"] or request["plan_id"] != ctx.plan_id:
            raise Invalid("denied")
        group, late = _load(ctx, request)
        if not group:
            raise Invalid("denied")
        _authorize(ctx, group, inspect=inspect)
        _authorize_fact_replay(ctx, group, late)
        if action == "resume":
            if late:
                raise Conflict("inspect_conflict")
            if group["state"] == "committed":
                return _receipt(ctx, group, "unchanged")
            return _resume(ctx, group)
        report, pairs = _report(ctx, group, request.get("copy_id"))
        if inspect:
            return report
        workspace.confirmation(request["confirmation"])
        accepted = request["accept_current"]
        if not isinstance(accepted, list) or sorted(accepted) != sorted(t["id"] for t in group["targets"]):
            raise Invalid("all_targets_required")
        if request["observed"] != report["observed"]:
            raise Conflict("inspect_again")
        intact = _intact(ctx, group, pairs)
        if _report(ctx, group)[0]["observed"] != report["observed"]:
            raise Conflict("inspect_again")
        _labels(ctx, group)
        group.setdefault("reviews", []).append(dict(request=request, actual=report))
        for t, pair in zip(group["targets"], pairs):
            t["accepted_copy"] = pair["saved"]
        group.update(state="reconciled", quarantined_ids=[] if intact else group["ids"])
        _save(ctx, group)
        return dict(state="reconciled", released_ids=group["ids"] if intact else [],
                    quarantined_ids=group["quarantined_ids"], revision=workspace.revision(ctx))
