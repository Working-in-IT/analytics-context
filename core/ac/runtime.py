"""Select a capable interpreter before importing the application or reading stdin."""
from datetime import datetime, timedelta
import json
import os
import sys

CANDIDATES = () if os.name == "nt" else ('/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3')
_MARK = '_ANALYTICS_CONTEXT_NEXT_PYTHON'


def probe():
    try:
        import sqlite3
        if datetime.fromisoformat('2026-01-01T00:00:00Z').utcoffset() != timedelta(0):
            return None
        db = sqlite3.connect(':memory:')
        try:
            db.execute('CREATE VIRTUAL TABLE terms USING fts5(word)')
            db.execute("INSERT INTO terms VALUES ('probe')")
            db.commit()
            data = db.serialize()
            other = sqlite3.connect(':memory:')
            try:
                other.deserialize(data)
                if other.execute("SELECT word FROM terms WHERE terms MATCH 'probe'").fetchone() != ('probe',):
                    return None
            finally:
                other.close()
        finally:
            db.close()
        backend = {"darwin": "darwin", "win32": "windows-ntfs"}.get(sys.platform, "unsupported")
        return dict(version="1.0.0-alpha.1", platform=sys.platform, backend=backend, workspace_checked=False,
                    executable=sys.executable, python=sys.version.split()[0],
                    sqlite=sqlite3.sqlite_version, utc=True, fts5=True, sqlite_roundtrip=True)
    except (ImportError, AttributeError, ValueError, OSError):
        return None
    except Exception as exc:
        if isinstance(exc, sqlite3.Error):
            return None
        raise


def ensure():
    # Only fixed installation paths are tried. Never search the user's knowledge folder.
    mark = os.environ.pop(_MARK, '')
    data = probe()
    if data:
        return data
    start = int(mark) if mark in ('1', '2', '3') else 0
    for i, py in enumerate(CANDIDATES[start:], start):
        if not os.access(py, os.X_OK) or os.path.realpath(py) == os.path.realpath(sys.executable):
            continue
        try:
            os.execve(py, [py, '-I', *sys.argv], dict(os.environ, **{_MARK:str(i+1)}))
        except OSError:
            continue
    print(json.dumps(dict(v=1,status='invalid',data={},issues=['runtime_unavailable',
        'Run ac.pyz with Python 3.11+ supporting UTC Z, SQLite FTS5, serialize and deserialize.'])))
    raise SystemExit(2)
