import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from tools.build import build
from tools.check_links import links, resolve


ROOT = Path(__file__).resolve().parents[1]


def references(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for folder in root.glob('*/references') for path in folder.rglob('*') if path.is_file()}


class Bundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.lab = Path(tmp.name).resolve()
        cls.out = cls.lab / 'new release'
        build(cls.out)
        cls.plugin = cls.out / 'plugin'

    def test_relocated_skill(self):
        for skill in (self.plugin / 'skills').iterdir():
            with self.subTest(skill=skill.name):
                copy = shutil.copytree(skill, self.lab / ('alone ' + skill.name))
                app = copy / 'scripts/ac.pyz'
                self.assertEqual(app.read_bytes(), (self.out / 'ac.pyz').read_bytes())
                root = copy / 'empty'
                root.mkdir()
                def invoke(*args, payload=None):
                    return subprocess.run([sys.executable, '-I', app, *args], cwd=self.lab,
                        env={'HOME': str(self.lab)}, text=True, input=json.dumps(payload),
                        check=True, capture_output=True).stdout
                self.assertIn('inspect', invoke('--help'))
                body = dict(v=1, view='metadata', access=dict(recipient='workspace-owner',
                            metadata=['inputs/'], share=['inputs/'], read=[], write=[], state='none'))
                self.assertEqual(json.loads(invoke('inspect','--root',root,payload=body))['status'],'ok')
                self.assertFalse(list(root.iterdir()))
                self.check_links(copy)

    def check_links(self, root):
        for doc in root.rglob('*.md'):
            for _, target in links(doc):
                if target.startswith(('https://', 'http://')):
                    continue
                try:
                    self.assertTrue(resolve(root, doc, target).is_file(), target)
                except (OSError, ValueError) as error:
                    self.fail(f'{doc}: {target} ({error})')

    def test_source_skill_links_match_distribution(self):
        source = ROOT / 'skills'
        for skill in source.glob('*/SKILL.md'):
            self.check_links(skill.parent)
        self.assertEqual(references(source), references(self.plugin / 'skills'))

    def test_nested_links(self):
        copy = shutil.copytree(self.plugin/'skills', self.lab/'link check')
        for skill in copy.iterdir():
            self.check_links(skill)
        with (copy/'analytics-review/references/cli.md').open('a') as f:
            f.write('[missing](broken.md)')
        with self.assertRaisesRegex(AssertionError,'broken.md'):
            self.check_links(copy/'analytics-review')

    def test_manifest_parity(self):
        manifests = [json.loads((self.plugin/name).read_text()) for name in
                     ('plugin.json','.codex-plugin/plugin.json','.claude-plugin/plugin.json')]
        self.assertEqual({m['name'] for m in manifests},{'analytics-context'})
        self.assertEqual(len({m['version'] for m in manifests}),1)
        for name in ('.agents/plugins/marketplace.json','.claude-plugin/marketplace.json'):
            catalog = json.loads((self.out/name).read_text())
            self.assertEqual(catalog['name'],'analytics-context-local')
            source = catalog['plugins'][0]['source']
            self.assertEqual(source if isinstance(source,str) else source['path'],'./plugin')

    def test_runtime_matches_all_skill_copies(self):
        import subprocess, sys
        app = self.out / 'ac.pyz'
        result = subprocess.run([sys.executable, '-I', app, 'doctor'], check=True, capture_output=True)
        runtime = json.loads(result.stdout)['data']
        self.assertEqual(runtime['version'], json.loads((self.plugin/'plugin.json').read_bytes())['version'])
        self.assertFalse(runtime['workspace_checked'])
        with zipfile.ZipFile(app) as archive:
            self.assertIn('ac/windows.py', archive.namelist())
        for skill in (self.plugin/'skills').iterdir():
            self.assertEqual((skill/'scripts/ac.pyz').read_bytes(), app.read_bytes())
            self.assertIn('PowerShell', (skill/'SKILL.md').read_text(encoding='utf8'))

    def test_operator_fixtures_are_excluded(self):
        fixtures = ROOT / 'tests/fixtures/v1'
        private_files = [fixtures / 'obligations.json', *(fixtures / 'methods').rglob('*')]
        excluded = {path.read_bytes() for path in private_files if path.is_file()}
        for path in self.out.rglob('*'):
            if not path.is_file():
                continue
            with self.subTest(path=path.relative_to(self.out)):
                self.assertTrue({'tests', 'fixtures'}.isdisjoint(path.relative_to(self.out).parts))
                self.assertNotEqual(path.name, 'obligations.json')
                self.assertNotIn(path.read_bytes(), excluded)
                if path == self.out / 'ac.pyz':
                    with zipfile.ZipFile(path) as archive:
                        for name in archive.namelist():
                            self.assertNotIn(archive.read(name), excluded, name)

    def test_clean_payload(self):
        sources = {doc.parent.name for doc in (ROOT / 'skills').glob('analytics-*/SKILL.md')}
        self.assertEqual({skill.name for skill in (self.plugin / 'skills').iterdir()}, sources)
        for skill in sources:
            copy = self.plugin / 'skills' / skill
            index = json.loads((copy / 'references/library/index.json').read_bytes())
            for method in index['methods']:
                self.assertTrue((copy / 'references' / method['path']).is_file(), method['path'])
        with zipfile.ZipFile(self.out/'ac.pyz') as archive:
            for name in archive.namelist():
                self.assertRegex(name,r'^(?:__main__|ac/[a-z_]+)\.py$')
        with self.assertRaises(FileExistsError):
            build(self.out)
