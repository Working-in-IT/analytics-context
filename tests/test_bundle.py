import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from tools.build import build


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
                import re
                for ref in re.findall(r'references/[\w.-]+\.md', (copy/'SKILL.md').read_text()):
                    self.assertTrue((copy/ref).is_file(), ref)

    def check_links(self, root):
        for doc in root.rglob('*.md'):
            for target in re.findall(r'\]\(([^)]+)\)',doc.read_text()):
                if '://' in target or target.startswith('#'):
                    continue
                path = (doc.parent/target.split('#')[0]).resolve()
                self.assertTrue(path.is_relative_to(root) and path.is_file(),target)

    def test_source_skill_links_match_distribution(self):
        source = Path(__file__).resolve().parents[1] / 'skills'
        self.check_links(source)
        for ref in (self.plugin / 'skills').glob('*/references/*.md'):
            local = source / ref.relative_to(self.plugin / 'skills')
            self.assertEqual(local.read_bytes(), ref.read_bytes(), str(local))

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

    def test_clean_payload(self):
        self.assertEqual(len(list((self.plugin/'skills').iterdir())),4)
        with zipfile.ZipFile(self.out/'ac.pyz') as archive:
            for name in archive.namelist():
                self.assertRegex(name,r'^(?:__main__|ac/[a-z_]+)\.py$')
        with self.assertRaises(FileExistsError):
            build(self.out)
