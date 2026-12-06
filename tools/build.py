"""Build a reproducible local release from an explicit list of distribution files."""
import argparse
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = {
    'plugin': 'plugin/plugin.json',
    'codex': 'plugin/.codex-plugin/plugin.json',
    'claude': 'plugin/.claude-plugin/plugin.json',
    'marketplace': '.agents/plugins/marketplace.json',
    'claude-marketplace': '.claude-plugin/marketplace.json',
}


def build(out: Path):
    out.mkdir(parents=True, exist_ok=False)
    def put(relative, data):
        path = out / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    modules = '__init__ paths windows workspace records publish writer decisions index context runtime links cli'.split()
    with zipfile.ZipFile(out / 'ac.pyz', 'x') as app:
        for name in ['__main__.py', *('ac/' + mod + '.py' for mod in modules)]:
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            app.writestr(info, (ROOT/'core'/name).read_bytes(),
                         compress_type=zipfile.ZIP_DEFLATED)
    for key, target in MANIFESTS.items():
        put(target, (ROOT/'packaging'/(key+'.json')).read_bytes())
    for action in ('setup','collect','context','review'):
        skill = Path('skills') / ('analytics-' + action)
        target = 'plugin' / skill
        document = (ROOT/skill/'SKILL.md').read_bytes()
        put(target/'SKILL.md', document)
        refs = set(re.findall(r'references/([\w.-]+\.md)', document.decode()))
        if 'cli.md' not in refs:
            raise ValueError(f'Missing CLI reference in {skill}')
        for name in refs:
            source = ROOT / ('docs' if name == 'cli.md' else 'methods') / name
            put(target/'references'/name, source.read_bytes())
        put(target/'scripts/ac.pyz', (out/'ac.pyz').read_bytes())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    build(parser.parse_args().out)
