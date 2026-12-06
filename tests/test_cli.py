"""Exercise only the public wire protocol in fresh Python processes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
APP = Path(os.environ.get('AC_TEST_APP', BASE/'core')).resolve()
EX = json.loads((BASE/'tests/expected/contract.json').read_text())
ASK = dict(ids=['weekly'], scope='web', question='Какое определение использовать для отчёта?',
           applies_to='недельный отчёт')


class Wire:
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lab = Path(tmp.name).resolve()
        self.root = self.lab/'store with spaces'
        self.receipt = self.lab/'receipt'
        self.fixture('prepare')
        self.access = EX[0]['access'].copy()

    def fixture(self, op):
        subprocess.run([sys.executable,'-m','tools.store_fixture',op,self.root,
                        '--receipt',self.receipt],cwd=BASE,check=True,capture_output=True)

    def call(self, op, payload=None, code=0, raw=None):
        run = subprocess.run([sys.executable,'-I' if APP.is_file() else '-E',APP,op,'--root',self.root],
            cwd=self.lab if op=='inspect' else self.root,env={'HOME':str(self.lab)},
            input=raw or json.dumps(dict(v=1,access=self.access) | (payload or {})),
            capture_output=True,text=True)
        self.assertEqual(run.stderr,'')
        response = json.loads(run.stdout)
        self.assertEqual(run.returncode,code,(op,response))
        self.assertEqual(set(response),{'v','status','data','issues'})
        if code==2:
            self.assertEqual(response['data'],{})
        self.response = response
        return response['data']

    def approve(self, request):
        view = self.call('preview-plan', dict(plan=request['plan']))
        return self.call('approve', request | dict(fingerprint=view['fingerprint'],
            confirmation=request['confirmation'] | dict(confirmed=True)))

    def snapshot(self):
        return self.call('inspect',dict(view='current'))

    def version(self):
        snap = self.snapshot()
        return dict(plan_id=snap['plan_id'],expected=snap['revision'])

    def blind(self):
        self.call('inspect',EX[1])
        self.approve(EX[2])
        self.batch = EX[4] | self.version()
        self.call('validate',self.batch)
        self.call('apply',self.batch)
        self.call('apply',self.batch)
        self.assertEqual(self.response['status'],'unchanged')

    def owner(self):
        card = self.root/'product/metrics.md'
        with card.open('a') as f:
            f.write('\n## Заметка к следующей проверке\nПроверить поздние оплаты\n')
        self.fixture('reveal')
        self.call('apply',EX[5] | self.version())
        self.assertTrue(self.call('pending')['questions'])
        self.choice = EX[6] | self.version()
        self.call('resolve',self.choice)
        self.call('resolve',self.choice)
        self.assertEqual(self.response['status'],'unchanged')
        self.assertIn('Проверить поздние оплаты',card.read_text())
        self.call('rebuild',dict(run_id='index') | self.version())


class Public(Wire, unittest.TestCase):
    def test_public_roundtrip(self):
        self.blind()
        self.assertIn('weekly',[c['id'] for c in self.call('search',dict(query='оплата',scope='web'))['candidates']])
        partial = self.call('assemble',ASK,3)
        self.assertTrue(partial['packet']['questions'])
        self.assertIn('q1',str(self.response['issues']))
        self.assertFalse(partial['packet']['decisions'])
        self.owner()
        self.root = self.root.rename(self.lab/'relocated store')
        final = self.call('assemble',ASK)
        self.assertTrue(final['packet']['decisions'])
        for data in (partial,final):
            for term in ('c4','c5','e4','e5','Назначение старого SQL неизвестно'):
                self.assertIn(term,data['markdown'])
                self.assertIn(term,str(data['packet']))
        self.assertIn('rule.weekly.weight',final['markdown'])
        self.assertFalse(self.call('assemble',ASK|dict(applies_to='иной отчёт'),3)['packet']['decisions'])

    def test_invalid_version_and_exit_codes(self):
        self.call('bad-private-value',code=2)
        for raw in ('{}','{"v":1}', '{"v":1,"v":1}', '[]','null','{'):
            self.call('inspect',code=2,raw=raw)
        for body in (dict(v=True),dict(v=2),dict(extra=True)):
            self.call('inspect',EX[1]|body,2)

    def test_no_hidden_state(self):
        self.access.update(state='none',read=[],write=[])
        self.call('inspect',EX[1])
        self.assertFalse((self.root/'.analytics-context').exists())

    def test_short_packet_keeps_caveats(self):
        self.blind()
        data = self.call('assemble',ASK|dict(limit=100),3)
        self.assertFalse(data['packet']['claims'])
        self.assertLessEqual(len(data['markdown']),100)

    def test_narrow_every_operation(self):
        self.blind()
        self.owner()
        def files():
            return {p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        before = files()
        full = self.access.copy()
        for key in ('read','share'):
            self.access = full | {key:['inputs/sources.md','product/']}
            for op,body,code in [('inspect',dict(view='current'),0),('pending',{},0),
                   ('search',dict(query='оплата',scope='web'),0),('assemble',ASK,3),
                   ('validate',self.batch,2),('apply',self.batch,2),('resolve',self.choice,2),
                   ('recover',dict(run_id='r2',group_id='g3',plan_id=self.choice['plan_id']),2),
                   ('rebuild',dict(run_id='i',plan_id=self.choice['plan_id'],expected='x'),2)]:
                self.call(op,body,code)
                for hidden in ('owner.md','rule.weekly.weight','Возвраты','product/metrics.md'):
                    self.assertNotIn(hidden,str(self.response),op)
            self.call('assemble',ASK|dict(ids=['e6']),2)
            denied = self.response
            self.call('assemble',ASK|dict(ids=['absent']),2)
            self.assertEqual(denied,self.response)
        self.access = full | dict(write=[],state='read')
        self.call('resolve',self.choice,2)
        self.call('apply',self.batch,2)
        self.call('assemble',ASK)
        self.assertEqual(before,files())

    def test_preview_and_legacy_approval_on_wire(self):
        request = EX[2]
        view = self.call('preview-plan', dict(plan=request['plan']))
        self.call('approve', request, 2)
        signed = request | dict(fingerprint=view['fingerprint'],
            confirmation=request['confirmation'] | dict(confirmed=True))
        self.call('approve', signed | dict(plan=request['plan'] | dict(scope='other')), 3)
        self.assertFalse((self.root/'.analytics-context').exists())
        self.assertEqual(self.call('approve',signed)['plan_id'],view['plan_id'])
        # A pre-0.5 workspace used a v1 header and a shorter receipt.
        header = self.root/'.analytics-context/workspace.json'
        legacy = json.loads(header.read_bytes())
        del legacy['approval_run']
        legacy['v'] = 1
        header.write_text(json.dumps(legacy))
        path = self.root/'.analytics-context/runs'/request['run_id']/'approval.json'
        path.write_text(json.dumps(dict(plan_id=view['plan_id'],confirmation=request['confirmation'])))
        before = path.read_bytes()
        self.assertEqual(self.snapshot()['plan_id'],view['plan_id'])
        self.call('approve',request,2)
        self.assertEqual(path.read_bytes(),before)
        self.assertEqual(json.loads(header.read_bytes()),legacy)
        self.approve(request | dict(run_id='upgrade'))
        self.assertEqual(json.loads(header.read_bytes())['approval_run'],'upgrade')
        self.assertEqual(path.read_bytes(),before)
