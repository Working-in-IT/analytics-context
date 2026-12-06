"""Reconstruct authorized facts first. SQLite accelerates lexical matching only."""
from collections import Counter, defaultdict, deque
from contextlib import closing
import json
import re
import sqlite3

from . import paths, records, workspace
from .paths import Conflict, Invalid, canonical, digest, identifier, locked

_CACHE = "cache/search.sqlite"
_MANIFEST = "cache/search.json"


def _links(row):
    for field in ("subject", "object", "question_id", "choice", "rule_id", "uncertainty_id", "previous"):
        if row.get(field):
            yield row[field]
    yield from row.get("depends_on", [])
    yield from row.get("options", [])
    yield from row.get("evidence", [])


def _binding(ctx, saved, mixed):
    # A private neighbour must not affect even the version shown for a public section.
    public = {k: saved[k] for k in ("fragment_sha256", "read_at")}
    if not mixed:
        public.update({k: saved[k] for k in ("path", "section", "lines") if k in saved})
    try:
        # projection already verified this stored binding against its registry
        # entry and current rights under the same lock. Never accept caller locators here.
        raw = paths._read(ctx, saved["path"], False)
        text = records._fragment(raw, saved)
        if digest(text.encode()) != saved["fragment_sha256"]:
            return public, False
        public["text"] = text
        if not mixed:
            public["sha256"] = digest(raw)
    except (Conflict, FileNotFoundError):
        return public, False
    return public, True


def projection(ctx):
    with locked(ctx):
        visible = paths.visible(ctx)
        hidden = paths.hidden_documents(ctx)
        rows = {}
        for key, entry in sorted(visible.items()):
            row = json.loads(paths.state_read(ctx, entry["file"]))
            if row.get("id") != key:
                raise Conflict("invalid_record")
            evidence = row["kind"] == "evidence"
            if evidence or "definition" in row:
                saved = row if evidence else row["definition"]
                if saved.get("path") not in entry["paths"] or not saved.get("fragment_sha256"):
                    continue
                binding, current = _binding(ctx, saved, saved["path"] in hidden)
                if evidence:
                    row = dict(binding, id=key, kind="evidence", freshness="current")
                else:
                    row["definition"] = binding
                if not current:
                    row["freshness"] = "stale"
            rows[key] = row

        # Drop dangling links transitively, including a rule whose decision is hidden.
        # An inaccessible caveat invalidates its guarded claims. A hidden
        # reopening likewise invalidates the older closure, leaving the issue open.
        guards = defaultdict(set)
        for key, entry in paths.registry(ctx).items():
            if not isinstance(entry, dict):
                continue
            for guarded in entry.get("guards", []):
                guards[guarded].add(key)
        while True:
            rules = {r["rule_id"] for r in rows.values() if r["kind"] == "decision"}
            missing = [i for i, r in rows.items() if not guards[i].issubset(rows)
                       or any(j not in rows for j in _links(r))
                       or (r["kind"] == "claim" and "applies_to" in r and i not in rules)]
            if not missing:
                break
            for i in missing:
                del rows[i]

        # The chosen alternative is a comparison link, not evidence for the new rule.
        for kind in ("claim", "decision", "uncertainty", "uncertainty_update"):
            for row in rows.values():
                if row["kind"] != kind:
                    continue
                deps = list(row["evidence"])
                if kind == "decision":
                    deps.append(row["rule_id"])
                if any(rows[i].get("freshness") == "stale" for i in deps):
                    row["freshness"] = "stale"
        return paths.redact(ctx, rows)


def _walk(rows, seeds):
    graph = defaultdict(set)
    for i, row in rows.items():
        for j in _links(row):
            if j in rows:
                graph[i].add(j)
                graph[j].add(i)
    queue = deque([[i] for i in seeds])
    seen = set(seeds)
    while queue:
        path = queue.popleft()
        yield path
        for j in sorted(graph[path[-1]] - seen):
            seen.add(j)
            queue.append(path + [j])


def _catalog(rows, query=None):
    counts = Counter(r["scope"] for r in rows.values() if r.get("scope"))
    by_id = query and re.fullmatch(r"scope-[0-9a-f]{64}", query)
    words = set(re.findall(r"\w+", query.casefold())) if query else set()
    result = []
    for label, count in sorted(counts.items()):
        key = "scope-" + digest(label.encode())
        if by_id and query != key:
            continue
        if (query is None or query == key or query.casefold() == label.casefold()
                or words and words.issubset(re.findall(r"\w+", label.casefold()))):
            result.append(dict(id=key, label=label, count=count))
    return result


def scopes(ctx, request):
    query = request.get("query")
    if request and (set(request) != {"query"} or not isinstance(query, str) or not query.strip()):
        raise Invalid("request")
    return dict(scopes=_catalog(projection(ctx), query))


def _select(rows, scope):
    matches = _catalog(rows, scope)
    if len(matches) > 1:
        raise Invalid("ambiguous_scope")
    if not matches:
        return None, {}
    label = matches[0]["label"]
    # Keep standalone dictionary entries searchable, but do not import
    # objects or evidence attached only to other scopes.
    here, elsewhere = set(), set()
    for row in rows.values():
        if "scope" in row:
            (here if row["scope"] == label else elsewhere).update(_links(row))
    excluded = elsewhere - here
    return label, {i:r for i,r in rows.items()
                   if r.get("scope", label) == label and i not in excluded}


def scoped_related(ctx, ids, scope):
    with locked(ctx):
        rows = projection(ctx)
        if scope is not None:
            scope, rows = _select(rows, scope)
        if not ids or any(identifier(i) not in rows for i in ids):
            raise Invalid("denied")
        return scope, [rows[p[-1]] for p in _walk(rows, sorted(set(ids)))]


def related(ctx, ids, scope=None):
    return scoped_related(ctx, ids, scope)[1]


def _db():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def _build(db, rows):
    db.executescript("""
        CREATE TABLE objects(id TEXT PRIMARY KEY, kind TEXT, scope TEXT);
        CREATE TABLE names(term TEXT, id TEXT, reason TEXT);
        CREATE INDEX lookup ON names(term);
        CREATE TABLE links(src TEXT, dst TEXT);
    """)
    try:
        db.execute("""CREATE VIRTUAL TABLE fragments USING fts5(
                    id UNINDEXED, body, tokenize="unicode61 tokenchars '_'")""")
    except sqlite3.OperationalError as exc:
        if "no such module: fts5" in str(exc):
            raise Invalid("fts5_unavailable") from exc
        raise
    for i, r in rows.items():
        db.execute("INSERT INTO objects VALUES(?,?,?)", (i, r["kind"], r.get("scope")))
        names = [(i, "id"), (r.get("name"), "name")]
        names.extend((a, "alias") for a in r.get("aliases", []))
        db.executemany("INSERT INTO names VALUES(?,?,?)",
                       ((s.casefold(), i, why) for s, why in names if s))
        db.executemany("INSERT INTO links VALUES(?,?)", ((i,j) for j in _links(r)))
        fields = [s for s, _ in names] + [r.get(k) for k in ("text","value","impact","relation","condition","missing_proof")]
        fields.extend([r.get("definition", {}).get("text"), *r.get("limitations", []),
                       *r.get("alternatives", [])])
        fields.append(r.get("reasoning"))
        for item in r.get("knowledge", []):
            fields.extend((item["text"], item["reasoning"]))
        db.execute("INSERT INTO fragments VALUES(?,?)", (i, " ".join(filter(None, fields))))
    db.commit()


def _version(ctx, rows):
    return digest(canonical([3, ctx.plan_id, rows]))


def rebuild(ctx, request):
    with locked(ctx, write=True):
        if not ctx.full or "rebuild" not in ctx.plan["actions"]:
            raise Invalid("denied")
        if set(request) != {"run_id", "plan_id", "expected"}:
            raise Invalid("request")
        identifier(request["run_id"])
        if request["plan_id"] != ctx.plan_id or request["expected"] != workspace.revision(ctx):
            raise Conflict("changed_snapshot")
        rows = projection(ctx)
        version = _version(ctx, rows)
        with closing(_db()) as db:
            _build(db, rows)
            data = db.serialize()
        paths.state_write(ctx, _CACHE, data)
        paths.state_write(ctx, _MANIFEST, canonical(dict(version=version, sha256=digest(data))))
        return dict(count=len(rows), version=version)


def _matches(db, terms, rows):
    hits = {}
    rank = {"id":0, "name":1, "alias":2, "text":3}

    def add(i, reason):
        if i in rows and (i not in hits or rank[reason] < rank[hits[i]]):
            hits[i] = reason

    for term in terms:
        for i, why in db.execute("SELECT id,reason FROM names WHERE term=?", (term.casefold(),)):
            add(i, why)
        words = re.findall(r"\w+", term)
        if words:
            phrase = '"' + " ".join(words) + '"'
            for i, in db.execute("SELECT id FROM fragments WHERE fragments MATCH ?", (phrase,)):
                add(i, "text")
    return dict(sorted(hits.items(), key=lambda pair: (rank[pair[1]], pair[0])))


def _lookup(ctx, rows, scoped, terms):
    # Check the authorized projection before opening any shared payload. Never
    # load an old database into partial sessions, even if it appears compatible.
    if ctx.state == "write" and ctx.full and rows.keys() == paths.registry(ctx).keys():
        try:
            manifest = json.loads(paths.state_read(ctx, _MANIFEST))
            if manifest["version"] == _version(ctx, rows):
                data = paths.state_read(ctx, _CACHE)
                if digest(data) == manifest["sha256"]:
                    with closing(_db()) as db:
                        db.deserialize(data)
                        return _matches(db, terms, scoped)
        except (FileNotFoundError, ValueError, TypeError, KeyError, sqlite3.DatabaseError):
            pass
    with closing(_db()) as db:
        _build(db, scoped)
        return _matches(db, terms, scoped)


def search(ctx, request):
    scope, variants = request.get("scope"), request.get("variants", [])
    if set(request) - {"query","scope","variants"} or not isinstance(variants, list):
        raise Invalid("request")
    terms = [request.get("query"), *variants]
    if not all(isinstance(s, str) and s.strip() for s in [scope, *terms]):
        raise Invalid("request")
    with locked(ctx):
        rows = projection(ctx)
        _, scoped = _select(rows, scope)
        if not scoped:
            return []
        hits = _lookup(ctx, rows, scoped, [s.strip() for s in terms])
        results = []
        for path in _walk(scoped, hits):
            i = path[-1]
            results.append(dict(id=i, kind=scoped[i]["kind"], reason=hits.get(i, "related"),
                                path=path, freshness=scoped[i].get("freshness", "unknown")))
        return results
