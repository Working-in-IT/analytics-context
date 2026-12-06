import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = Path(os.environ.get('AC_TEST_APP', ROOT/'core')).resolve()


class Runtime(unittest.TestCase):
    def test_doctor_without_workspace(self):
        with tempfile.TemporaryDirectory() as d:
            for py in dict.fromkeys([sys.executable, '/usr/bin/python3']):
                if not Path(py).is_file():
                    continue
                result = subprocess.run([py, '-I', APP, 'doctor'], cwd=d, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                data = json.loads(result.stdout)['data']
                self.assertTrue(all(data[k] for k in ('utc','fts5','sqlite_roundtrip')))
                self.assertTrue(Path(data['executable']).is_absolute())
                self.assertEqual(list(Path(d).iterdir()), [])

    def test_no_compatible_runtime_stops_before_operation(self):
        from core.ac import runtime
        with patch.object(runtime, 'probe', return_value=None), patch.object(runtime, 'CANDIDATES', ()):
            with self.assertRaises(SystemExit) as stop, patch('sys.stdout') as output:
                runtime.ensure()
            self.assertEqual(stop.exception.code, 2)
            self.assertIn('runtime_unavailable', output.write.call_args_list[0].args[0])

    def test_fallback_preserves_input(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            body = dict(v=1, view='metadata', access=dict(recipient='workspace-owner',
                metadata=[], share=[], read=[], write=[], state='none'))
            proc = subprocess.run(['/usr/bin/python3' if Path('/usr/bin/python3').exists() else sys.executable,
                '-I', APP,'inspect','--root',root],input=json.dumps(body),text=True,capture_output=True)
            self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
            self.assertEqual(list(root.iterdir()),[])
