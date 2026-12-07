"""Descriptor-relative filesystem access for a trusted local, single-owner workspace."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import threading
import unicodedata
import uuid
import weakref

STATE = ".analytics-context"
WINDOWS = os.name == "nt"
if not WINDOWS:
    import fcntl
    DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


class Invalid(ValueError):
    pass


class Conflict(RuntimeError):
    pass


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", value):
        raise Invalid("invalid_id")
    return value


def key(name):
    return unicodedata.normalize("NFD", name).casefold()


def windows_name(name):
    device = name.split(".", 1)[0].rstrip().upper()
    if (not name or name.endswith((".", " ")) or not name.isprintable()
            or any(c in '<>:"/\\|?*' for c in name)
            or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|CLOCK\$|(?:COM|LPT)[0-9¹²³]", device)):
        raise Invalid("unsafe_windows_path")


if WINDOWS:
    from . import windows


def parts(rel, *, internal=False):
    if not isinstance(rel, str):
        raise Invalid("invalid_path")
    names = rel.split("/")
    if any(n in ("", ".", "..") or n != n.strip() or "\\" in n or ":" in n
           or not n.isprintable() or (not internal and key(n) == STATE) for n in names):
        raise Invalid("invalid_path")
    if WINDOWS:
        for n in names:
            windows_name(n)
    return names


def rules(values):
    if not isinstance(values, list):
        raise Invalid("invalid_access")
    for value in values:
        parts(value.removesuffix("/") if isinstance(value, str) else value)
    if len(set(values)) != len(values):
        raise Invalid("invalid_access")
    return tuple(values)


def covers(grants, rel):
    return any(rel == g or (g.endswith("/") and rel.startswith(g)) for g in grants)


def _name(fd, name):
    matches = [n for n in os.listdir(fd) if key(n) == key(name)]
    if matches and matches != [name]:
        # macOS enumerates decomposed Unicode names on some volumes.
        if len(matches) != 1 or unicodedata.normalize("NFC", matches[0]) != unicodedata.normalize("NFC", name):
            raise Invalid("ambiguous_path")


def _dir(fd, name, create=False):
    _name(fd, name)
    try:
        return os.open(name, DIR, dir_fd=fd)
    except FileNotFoundError:
        if not create:
            raise
        try:
            os.mkdir(name, 0o700, dir_fd=fd)
            os.fsync(fd)
        except FileExistsError:
            pass
        return _dir(fd, name)
    except OSError as exc:
        raise Invalid("unsafe_directory") from exc


def _root(root, *, checked=False):
    if WINDOWS:
        return windows.Directory(root)
    if not root.is_absolute() or root.anchor != "/" or ".." in root.parts:
        raise Invalid("physical_root_required")
    fd = os.open("/", DIR)
    try:
        for name in root.parts[1:]:
            child = os.open(name, DIR, dir_fd=fd) if checked else _dir(fd, name)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


@dataclass(frozen=True, init=False, eq=False)
class Access:
    root: Path
    fd: int
    recipient: str
    state: str
    metadata: tuple
    read: tuple
    share: tuple
    write: tuple

    def __init__(self, root, access):
        fields = ("metadata", "read", "share", "write")
        if (not isinstance(access, dict) or set(access) != {*fields, "recipient", "state"}
                or access["recipient"] != "workspace-owner"
                or access["state"] not in ("none", "read", "write")):
            raise Invalid("invalid_access")
        for field in fields:
            object.__setattr__(self, field, rules(access[field]))
        for field in ("recipient", "state"):
            object.__setattr__(self, field, access[field])
        object.__setattr__(self, "root", Path(root))
        object.__setattr__(self, "fd", _root(self.root))
        object.__setattr__(self, "_close", weakref.finalize(self, type(self.fd).close if WINDOWS else os.close, self.fd))
        object.__setattr__(self, "_local", threading.local())

    def close(self):
        self._close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    @property
    def plan(self):
        from .workspace import current
        return current(self)["plan"]

    @property
    def plan_id(self):
        from .workspace import current
        return current(self)["plan_id"]

    @property
    def full(self):
        return all(covers(self.read, p) and covers(self.share, p) for p in self.plan["read"])


@contextmanager
def parent(ctx, rel, *, internal=False, create=False):
    if not ctx._close.alive or internal and ctx.state == "none" or create and ctx.state != "write":
        raise Invalid("denied")
    names = parts(rel, internal=internal)
    if internal:
        names.insert(0, STATE)
    if WINDOWS:
        with windows.parent(ctx, names, create) as pair:
            yield pair
        return
    fd = _root(ctx.root, checked=True)
    try:
        if not os.path.samestat(os.fstat(fd), os.fstat(ctx.fd)):
            raise Invalid("changed_root")
        for name in names[:-1]:
            child = _dir(fd, name, create)
            os.close(fd)
            fd = child
        _name(fd, names[-1])
        yield fd, names[-1]
    finally:
        os.close(fd)


def _regular(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Invalid("unsafe_file")
    return info


def root_names(ctx):
    return os.listdir(windows.native(ctx.fd.path) if WINDOWS else ctx.fd)


def root_identity(ctx):
    if WINDOWS:
        return windows.identity(ctx.fd.h)
    i = os.fstat(ctx.fd)
    return [i.st_dev, i.st_ino]


def _stat(fd, name):
    if WINDOWS:
        return windows.metadata(fd, name)
    return _regular(os.stat(name, dir_fd=fd, follow_symlinks=False))


def _open(fd, name, flags=os.O_RDONLY):
    if WINDOWS:
        return windows.file(fd, name, flags)
    try:
        file = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=fd)
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise Invalid("unsafe_file") from exc
    try:
        if not os.path.samestat(_regular(os.fstat(file)), _stat(fd, name)):
            raise Invalid("changed_file")
        return file
    except BaseException:
        os.close(file)
        raise


def _read(ctx, rel, internal):
    with parent(ctx, rel, internal=internal) as (fd, name):
        with os.fdopen(_open(fd, name), "rb") as stream:
            return stream.read()


def state_read(ctx, rel):
    return _read(ctx, rel, True)


def state_write(ctx, rel, data):
    if ctx.state != "write":
        raise Invalid("denied")
    with parent(ctx, rel, internal=True, create=True) as (fd, name):
        try:
            _stat(fd, name)
        except FileNotFoundError:
            pass
        if WINDOWS:
            return windows.state_write(fd, name, data)
        temp = ".tmp-" + uuid.uuid4().hex
        with os.fdopen(_open(fd, temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        with parent(ctx, rel, internal=True) as (again, _):
            if not os.path.samestat(os.fstat(fd), os.fstat(again)):
                raise Conflict("changed_directory")
            os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
            os.fsync(fd)


@contextmanager
def locked(ctx, write=False, *, setup=False):
    if ctx.state == "none" or write and ctx.state != "write" or setup and not write:
        raise Invalid("denied")
    active = getattr(ctx._local, "exclusive", None)
    if active is not None:
        if write and not active:
            raise Invalid("lock_upgrade")
        yield
        return
    try:
        with parent(ctx, "lock", internal=True, create=setup) as (fd, name):
            flags = os.O_RDWR if write else os.O_RDONLY
            if setup:
                try:
                    _stat(fd, "workspace.json")
                except FileNotFoundError:
                    flags |= os.O_CREAT
            lock = _open(fd, name, flags)
    except FileNotFoundError as exc:
        raise Invalid("missing_lock") from exc
    try:
        if WINDOWS:
            windows.lock(lock, write)
        else:
            fcntl.flock(lock, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        with parent(ctx, "lock", internal=True) as (fd, name):
            same = windows.same_lock(lock, fd, name) if WINDOWS else os.path.samestat(os.fstat(lock), _stat(fd, name))
            if not same:
                raise Invalid("changed_lock")
        ctx._local.exclusive = write
        yield
    finally:
        ctx._local.exclusive = None
        os.close(lock)


def walk(ctx, rel, *, internal=False):
    """Yield names and types without opening regular files."""
    try:
        with parent(ctx, rel, internal=internal) as (fd, name):
            if WINDOWS:
                children = windows.children(fd, name)
            else:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if not stat.S_ISDIR(info.st_mode):
                    _regular(info)
                    children = None
                else:
                    sub = _dir(fd, name)
                    try:
                        children = sorted(os.listdir(sub))
                    finally:
                        os.close(sub)
            if children is None:
                yield rel, "file"
                return
    except FileNotFoundError:
        return
    yield rel, "directory"
    for child in children:
        yield from walk(ctx, f"{rel}/{child}", internal=internal)


def state_files(ctx, rel):
    return [p for p, kind in walk(ctx, rel, internal=True) if kind == "file"]


def quarantine(ctx, *, recovering=None):
    ids, targets, pending = set(), set(), {}
    for path in state_files(ctx, "runs"):
        if not path.endswith("/journal.json"):
            continue
        raw = state_read(ctx, path)
        group = json.loads(raw)
        from .writer import check_journal
        late = check_journal(ctx, path, group)
        if not late and group.get("state") == "committed":
            continue
        if not late and group.get("state") == "reconciled":
            remaining = group.get("quarantined_ids", [])
            if remaining:
                ids.update(remaining)
                if path != recovering:
                    targets.update(t["path"] for t in group["targets"])
                pending[path] = digest(raw)
            continue
        if "ids" not in group or "targets" not in group:
            raise Conflict("incomplete_journal")
        pending[path] = digest(raw)
        ids.update(group["ids"])
        if path != recovering:
            targets.update(t["path"] if isinstance(t, dict) else t for t in group["targets"])
    return ids, targets, pending


def registry(ctx):
    try:
        return json.loads(state_read(ctx, "visibility.json"))
    except FileNotFoundError:
        return {}


def readable(ctx, rel, plan):
    return all(covers(g, rel) for g in (ctx.read, ctx.share, plan["read"]))


def _mentions_hidden_document(value, blocked):
    return any(path in value for path in blocked)


def fact_visibility(row):
    """Capture the private fields needed to repeat a fact's redaction check."""
    keys, strings = set(), set()

    def collect(value):
        if isinstance(value, dict):
            keys.update(value)
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)
        elif isinstance(value, str):
            strings.add(value)

    collect(row)
    locations = []
    if row["type"] == "source":
        payload = row["payload"]
        locations = [payload["locator"]["path"]]
        if "destination" in payload:
            locations.append(payload["destination"])
    return dict(keys=sorted(keys), strings=sorted(strings), locations=locations)


def _fact_hidden(ctx, plan, visibility, blocked):
    return (not blocked.isdisjoint(visibility["keys"])
            or any(_mentions_hidden_document(value, blocked) for value in visibility["strings"])
            or any(path in blocked or not readable(ctx, path, plan)
                   for path in visibility["locations"]))


def _navigation_visibility(ctx, plan, rows, entries, blocked, navigation, pinned):
    from .facts import close_visibility

    # A linked section can make its page mixed without revoking an
    # independent binding on that page or an unrelated output in the group.
    while True:
        before = len(blocked)
        for destination, sources in navigation.items():
            if any(path in blocked or not readable(ctx, path, plan) for path in sources):
                blocked.add(destination)
        allowed = {name: row for name, row in rows.items()
                   if all(path not in blocked and readable(ctx, path, plan)
                          for path in entries[name].get("navigation_paths", []))}
        permitted = close_visibility(allowed, entries, pinned=pinned) if len(allowed) != len(rows) else rows
        for name in rows.keys() - permitted.keys():
            row = rows[name]
            loc = row if row["kind"] == "evidence" else row.get("definition")
            if loc:
                blocked.add(loc["path"])
        if len(blocked) == before:
            return permitted


def _view(ctx, *, recovering=None, recovering_ids=(), authority=None):
    """Compute record and mixed-document visibility together."""
    from .facts import close_visibility

    with locked(ctx):
        plan = ctx.plan
        denied, blocked, _ = quarantine(ctx, recovering=recovering)
        entries = registry(ctx)
        rows, damaged = {}, {}
        authority = authority or {}
        recovering_ids = set(recovering_ids)
        for id_, entry in entries.items():
            if id_ in denied or not isinstance(entry, dict):
                continue
            deps = entry.get("paths")
            if not isinstance(deps, list) or not deps:
                continue
            if entry.get("file") not in (f"records/{identifier(id_)}.json", f"decisions/{id_}.json"):
                continue
            if not all(p not in blocked and readable(ctx, p, plan) for p in deps):
                continue
            try:
                raw = state_read(ctx, entry["file"])
            except FileNotFoundError:
                raw = None
            if raw is None or entry.get("sha256") and digest(raw) != entry["sha256"]:
                saved = authority.get(STATE + "/" + entry["file"])
                if (saved and saved["sha256"] == entry.get("sha256")
                        and (entry.get("kind") != "fact" or "fact_visibility" in saved)):
                    # Authorization of recovery uses the checked topology of the
                    # original version. A changed payload cannot grant visibility.
                    damaged[id_] = saved
                    rows[id_] = saved["row"]
                continue
            row = json.loads(raw)
            if row.get("id") != id_:
                raise Conflict("invalid_record")
            rows[id_] = row

        for name, deps in document_dependencies(ctx).items():
            if any(not readable(ctx, p, plan) for p in deps):
                blocked.add(name)
        publications = document_origins(ctx, recovering=recovering)
        navigation = {path: set().union(*(sources for sources, _ in sections))
                      for path, sections in navigation_sections(ctx, recovering=recovering).items()}
        pinned = {i: observation["references"] for i, observation in damaged.items()}
        if not ctx.full:
            blocked.update(plan["write"])
        while True:
            before = len(blocked)
            rows = close_visibility(rows, entries, pinned=pinned)
            for name in entries.keys() - rows.keys() - recovering_ids:
                if isinstance(entries[name], dict):
                    blocked.update(entries[name].get("targets", []))
            permitted = _navigation_visibility(ctx, plan, rows, entries, blocked, navigation, pinned)
            for path, groups in publications.items():
                if any(origins - permitted.keys() for origins, _ in groups):
                    blocked.add(path)
            hidden_facts = [name for name, row in rows.items() if row["kind"] == "fact"
                            and _fact_hidden(ctx, plan, fact_visibility(row), blocked)]
            hidden_facts.extend(name for name, saved in damaged.items()
                                if name in rows and "fact_visibility" in saved
                                and _fact_hidden(ctx, plan, saved["fact_visibility"], blocked))
            if not hidden_facts and len(blocked) == before:
                return {name: entries[name] for name in permitted}, permitted, blocked
            for name in set(hidden_facts):
                del rows[name]


def visible(ctx):
    return _view(ctx)[0]


def document_dependencies(ctx):
    """Track every published document, including additions with no record ID."""
    result = {}
    for path in state_files(ctx, "runs"):
        if not path.endswith("/journal.json"):
            continue
        group = json.loads(state_read(ctx, path))
        deps = {p for p in group.get("document_dependencies", group["dependencies"])
                if not p.startswith(STATE + "/")}
        for target in group["targets"]:
            name = target["path"]
            if not name.startswith(STATE + "/"):
                result.setdefault(name, set()).update(deps)
    return result


def link_sections(sections):
    return [(set(section["paths"]), {heading: section["sha256"]}) for heading, section in sections.items()]


def navigation_sections(ctx, *, recovering=None):
    result = {}
    for path in state_files(ctx, "runs"):
        if not path.endswith("/journal.json") or path == recovering:
            continue
        group = json.loads(state_read(ctx, path))
        for name, sections in group.get("navigation", {}).items():
            result.setdefault(name, []).extend(link_sections(sections))
    return result


def document_origins(ctx, *, recovering=None):
    """Locate sections published from typed findings in committed or pending groups."""
    result = {}
    for path in state_files(ctx, "runs"):
        if not path.endswith("/journal.json") or path == recovering:
            continue
        group = json.loads(state_read(ctx, path))
        origins = set(group.get("origins", []))
        origins.update(name for name, label in group["labels"].items()
                       if label.get("kind") == "fact")
        if not origins:
            continue
        sections = group.get("sections", {})
        for target in group["targets"]:
            name = target["path"]
            if not name.startswith(STATE + "/"):
                result.setdefault(name, []).append((origins, sections.get(name, {})))
    return result


def hidden_documents(ctx):
    return _view(ctx)[2]


def allowed(ctx, rel, write=False):
    parts(rel)
    with locked(ctx):
        plan = ctx.plan
        if not readable(ctx, rel, plan) or rel in hidden_documents(ctx):
            raise Invalid("denied")
        try:
            with parent(ctx, rel) as (fd, name):
                _stat(fd, name)
            action = "append"
        except FileNotFoundError:
            action = "create"
        if write and (ctx.state != "write" or not ctx.full or not covers(ctx.write, rel)
                      or rel not in plan["write"] or action not in plan["actions"]
                      or action == "append" and not plan["retain_displaced"]):
            raise Invalid("denied")
        return ctx.root / rel


def read_bytes(ctx, rel):
    with locked(ctx):
        allowed(ctx, rel)
        return _read(ctx, rel, False)


def redact(ctx, obj, *, blocked=None):
    """Remove mixed-document locators, including their version and link metadata."""
    if blocked is None:
        blocked = hidden_documents(ctx)

    def clean(value):
        if isinstance(value, dict):
            if isinstance(value.get("path"), str) and value["path"] in blocked:
                return None
            return {k: clean(v) for k, v in value.items() if k not in blocked}
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, str) and _mentions_hidden_document(value, blocked):
            return None
        return value

    return clean(obj)
