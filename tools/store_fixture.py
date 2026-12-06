"""Facilitator only. Stop clients before use. Keep the receipt directory private.

To transfer, copy the closed workspace, keep the original available to the
facilitator alone and run rebind on the new copy before retiring the original.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import uuid

DEMO = Path(__file__).resolve().parents[1] / "tests/fixtures/store"
OWNER = "inputs/owner.md"
CARD = "product/metrics.md"


def sections():
    text = (DEMO / "sources.md").read_text(encoding="utf-8")
    headings = list(re.finditer(r"^## S(\d+)\.", text, re.M))
    if [h[1] for h in headings] != list("123456"):
        raise ValueError("unexpected dossier sections")
    for i, start in enumerate(headings):
        end = headings[i+1].start() if i+1 < len(headings) else len(text)
        yield text[start.start():end].strip() + "\n"


def paths(root, receipt):
    root, receipt = root.absolute(), receipt.absolute()
    for path in (root, receipt):
        if path.resolve() != path or path.is_symlink():
            raise ValueError("link or nonphysical path")
    if receipt.is_relative_to(root) or root.is_relative_to(receipt):
        raise ValueError("keep receipt outside workspace")
    return root, receipt


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity(root):
    info = root.stat(follow_symlinks=False)
    return dict(root=str(root), device=info.st_dev, inode=info.st_ino)


def snapshot(root):
    result = {}
    def visit(fd, prefix):
        for name in os.listdir(fd):
            key = prefix + name
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            mode = stat.S_IMODE(info.st_mode)
            if stat.S_ISDIR(info.st_mode):
                result[key + "/"] = (mode, None)
                child = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    visit(child, key + "/")
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                with os.fdopen(child, "rb") as stream:
                    result[key] = (mode, hashlib.file_digest(stream, "sha256").hexdigest())
            else:
                raise ValueError("link or special file")
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        visit(fd, "")
    finally:
        os.close(fd)
    return result


def create(parent, name, data, mode):
    fd = os.open(parent, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        target = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         mode, dir_fd=fd)
        with os.fdopen(target, "wb") as stream:
            stream.write(data)
    finally:
        os.close(fd)


def save(receipt, state):
    with tempfile.NamedTemporaryFile(dir=receipt.parent, delete=False) as stream:
        stream.write(json.dumps(state).encode())
    os.replace(stream.name, receipt)


def prepare(root: Path, receipt: Path) -> None:
    root, receipt = paths(root, receipt)
    if root.exists() and any(root.iterdir()):
        raise ValueError("workspace not empty")
    if receipt.exists():
        raise ValueError("receipt already exists")
    blocks = list(sections())
    inputs = {"inputs/sources.md": "\n".join(blocks[:5]).encode(),
              "inputs/weekly/daily.csv": (DEMO / "weekly/daily.csv").read_bytes(),
              CARD: "# Метрики\n\nСохранить заметку владельца\n".encode()}
    receipt.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    (root / "inputs").mkdir()
    (root / "inputs/weekly").mkdir()
    (root / "product").mkdir()
    for key, data in inputs.items():
        path = root / key
        create(path.parent, path.name, data, 0o600 if key == CARD else 0o444)
    state = dict(identity(root), trial=uuid.uuid4().hex,
                 initial={k: digest(v) for k, v in inputs.items()}, owner=None)
    create(receipt.parent, receipt.name, json.dumps(state).encode(), 0o600)


def checked(root, state):
    if any(state[k] != v for k, v in identity(root).items()):
        raise ValueError("inactive workspace")
    tree = snapshot(root)
    hashes = {k: h for k, (_, h) in tree.items() if h is not None}
    if hashes.get(OWNER) != state["owner"] or OWNER + "/" in tree:
        raise ValueError("unconfirmed or changed owner")
    blocks = list(sections())
    expected = {"inputs/sources.md": digest("\n".join(blocks[:5]).encode()),
                "inputs/weekly/daily.csv": digest((DEMO / "weekly/daily.csv").read_bytes())}
    if any(hashes.get(k) != v or state["initial"].get(k) != v for k, v in expected.items()):
        raise ValueError("changed inputs")
    if set(k for k in hashes if k.startswith("inputs/")) - expected.keys() - {OWNER}:
        raise ValueError("unexpected inputs")
    if CARD not in hashes or (state["owner"] and state["owner"] != digest(blocks[5].encode())):
        raise ValueError("missing card or changed owner source")
    return tree, blocks[5].encode()


def reveal(root: Path, receipt: Path) -> None:
    root, receipt = paths(root, receipt)
    state = json.loads(receipt.read_bytes())
    _, data = checked(root, state)
    if state["owner"] is None:
        create(root / "inputs", "owner.md", data, 0o444)
        save(receipt, dict(state, owner=digest(data)))


def rebind(root: Path, receipt: Path) -> None:
    root, receipt = paths(root, receipt)
    state = json.loads(receipt.read_bytes())
    old, _ = paths(Path(state["root"]), receipt)
    original, _ = checked(old, state)
    if root.is_relative_to(old) or old.is_relative_to(root) or snapshot(root) != original:
        raise ValueError("workspace snapshot mismatch")
    save(receipt, dict(state, **identity(root)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = {"prepare": prepare, "reveal": reveal, "rebind": rebind}
    parser.add_argument("action", choices=actions)
    parser.add_argument("root", type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    try:
        actions[args.action](args.root, args.receipt)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))
