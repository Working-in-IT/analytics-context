"""Rebuild the portable distribution, compare with the installable tree and write a ZIP."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import zipfile

from tools.build import ROOT, build


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sync', action='store_true', help='refresh generated files in this checkout')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / 'release'
        build(stage)
        payload = files(stage)
        # Keep links from source SKILL.md readable on GitHub at their original URLs.
        references = {name.removeprefix('plugin/'): data for name, data in payload.items()
                      if name.startswith('plugin/skills/') and '/references/' in name}
        if args.sync:
            for name in payload:
                target = ROOT / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(stage / name, target)
            for name, data in references.items():
                target = ROOT / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        installed = {'ac.pyz': (ROOT / 'ac.pyz').read_bytes()}
        for directory in ('.agents', '.claude-plugin', 'plugin'):
            installed.update({directory + '/' + key: value for key, value in files(ROOT / directory).items()})
        mismatch = sorted(k for k in payload.keys() | installed.keys() if payload.get(k) != installed.get(k))
        source_refs = {p.relative_to(ROOT).as_posix(): p.read_bytes()
                       for p in (ROOT / 'skills').glob('*/references/*.md')}
        mismatch.extend(sorted(k for k in references.keys() | source_refs.keys()
                               if references.get(k) != source_refs.get(k)))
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
