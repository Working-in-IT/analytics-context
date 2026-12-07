"""Rebuild the portable distribution, compare with the installable tree and write a ZIP."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import tempfile
import zipfile

from core.ac.paths import key, windows_name
from tools.build import ROOT, _portable_layout, build


def _contents(path):
    """Enumerate generated directories and physical files without following links."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        if stat.S_ISDIR(info.st_mode):
            yield path, None
            names = set()
            for child in path.iterdir():
                windows_name(child.name)
                canonical = key(child.name)
                if canonical in names:
                    raise ValueError(f"Colliding generated path: {child}")
                names.add(canonical)
                yield from _contents(child)
            return
        if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            yield path, path.read_bytes()
            return
    raise ValueError(f"Expected a physical generated file or directory: {path}")


def _installed(references):
    source_dirs = {"/".join(name.split("/")[:3]) for name in references}
    locations = {"ac.pyz", ".agents", ".claude-plugin", "plugin"} | source_dirs
    roots = []
    for location in sorted(locations):
        target = ROOT / location
        roots.extend(child for child in target.parent.iterdir() if key(child.name) == key(target.name))
    return {path.relative_to(ROOT).as_posix(): data
            for root in roots for path, data in _contents(root)}


def _verify_names(expected, actual):
    layout = _portable_layout(expected)
    for name, data in actual.items():
        entry = layout.get(key(name))
        if entry and entry != (name, data is None):
            raise ValueError(f"Colliding generated path: {name} (expected {entry[0]})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sync', action='store_true', help='refresh generated files in this checkout')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / 'release'
        build(stage)
        payload = {path.relative_to(stage).as_posix(): data
                   for path, data in _contents(stage) if data is not None}
        # Keep links from source SKILL.md readable on GitHub at their original URLs.
        references = {name.removeprefix('plugin/'): data for name, data in payload.items()
                      if name.startswith('plugin/skills/') and '/references/' in name}
        expected = payload | references
        actual = _installed(references)
        _verify_names(expected, actual)
        if args.sync:
            for name, data in expected.items():
                target = ROOT / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            actual = _installed(references)
        installed = {name: data for name, data in actual.items() if data is not None}
        mismatch = sorted(k for k in expected.keys() | installed.keys()
                          if expected.get(k) != installed.get(k))
        if mismatch:
            raise SystemExit('Generated files differ. Review and run with --sync: ' + ', '.join(mismatch))
        version = json.loads(payload['plugin/plugin.json'])['version']
        target = ROOT / 'dist' / ('analytics-context-' + version + '.zip')
        target.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(target, 'w') as archive:
            for name, data in sorted(payload.items()):
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(target) as archive:
            if {k: archive.read(k) for k in archive.namelist()} != payload:
                raise SystemExit('ZIP verification failed')
        print(hashlib.sha256(target.read_bytes()).hexdigest(), target.name)


if __name__ == '__main__':
    main()
