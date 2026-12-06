from pathlib import Path
import tempfile
import unittest

from ac import context, decisions, paths, records, workspace, writer
from tests.support import approval, approved, proposal, rights, signed_plan


class Uncertainty(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'store'
        self.ctx = self.enterContext(approved(self.root))
        self.batch = proposal(self.root)
        self.u = dict(id='gap',kind='uncertainty',scope='web',condition='Events repeat',
                      alternatives=['Retries','Distinct purchases'],depends_on=['c4'],
                      evidence=['e4'],impact='Counts may differ',missing_proof='Inspect raw IDs')
        self.batch['records'].append(self.u)
        self.req = dict(ids=['c4'],scope='web',question='Which events?')
        self.proof = dict(id='raw',kind='evidence',path='inputs/raw.csv')
        self.update = dict(id='done',kind='uncertainty_update',scope='web',uncertainty_id='gap',
                           previous='gap',status='closed',evidence=['raw'],text='IDs match retries')

    def apply(self,*rows):
        if rows:
            self.batch.update(records=list(rows),questions=[],additions=[],group_id=rows[-1]['id'],
                              expected=workspace.revision(self.ctx))
        writer.apply(self.ctx,self.batch)

    def packet(self,ctx=None):
        return context.assemble(ctx or self.ctx,self.req)['packet']

    def test_history_and_recheck(self):
        self.apply()
        self.assertEqual(self.packet()['uncertainties'][0]['status'],'open')
        self.assertIn('gap',context.assemble(self.ctx,self.req)['markdown'])
        file = self.root/self.proof['path']
        file.write_text('id\n1')
        self.apply(self.proof,self.update)
        gap = self.packet()['uncertainties'][0]
        self.assertEqual(gap['status'],'closed')
        self.assertEqual(gap['updates'][0]['text'],self.update['text'])
        self.assertTrue(decisions.pending(self.ctx)['questions'])
        with paths.Access(self.root,rights(share=['inputs/sources.md','product/'],state='read')) as limited:
            self.assertEqual(self.packet(limited)['uncertainties'][0]['status'],'open')
            self.assertNotIn('IDs match retries',str(self.packet(limited)))
        with self.assertRaises(paths.Conflict):
            self.apply(dict(self.update,id='fork',status='open'))
        file.write_text('changed')
        self.assertEqual(self.packet()['uncertainties'][0]['status'],'open')
        self.apply(dict(self.update,id='review',status='open',previous='done',evidence=['e4']))
        self.assertEqual(len(self.packet()['uncertainties'][0]['updates']),2)

    def test_reopened_requires_new_proof_and_replay_stays_valid(self):
        self.apply()
        (self.root/self.proof['path']).write_text('id\n1')
        self.apply(self.proof,self.update)
        self.assertEqual(writer.apply(self.ctx,self.batch)['state'],'unchanged')
        self.apply(dict(self.update,id='review',status='open',previous='done'))
        again = dict(self.update,id='again',previous='review')
        with self.assertRaisesRegex(paths.Invalid,'independent_evidence_required'):
            self.apply(again)
        copy = dict(self.proof,id='copy',path='inputs/copy.csv')
        (self.root/copy['path']).write_text('id\n1')
        with self.assertRaisesRegex(paths.Invalid,'independent_evidence_required'):
            self.apply(copy,dict(again,evidence=['copy']))
        (self.root/copy['path']).write_text('independent recheck')
        self.apply(copy,dict(again,evidence=['copy']))
        self.assertEqual(self.packet()['uncertainties'][0]['status'],'closed')

    def test_reject_recycled_evidence_and_scope(self):
        self.apply()
        with self.assertRaises(paths.Invalid):
            self.apply(dict(self.update,evidence=['e5']))
        with self.assertRaises(paths.Invalid):
            self.apply(dict(self.u,id='other',scope='elsewhere'))

    def test_hidden_condition_cannot_leave_an_unqualified_claim(self):
        gap = self.batch['records'].pop()
        self.apply()
        (self.root/self.proof['path']).write_text('sensitive')
        self.apply(self.proof,dict(gap,evidence=['raw']))
        with paths.Access(self.root,rights(share=['inputs/sources.md','product/'],state='read')) as limited:
            with self.assertRaises(paths.Invalid):
                self.packet(limited)

    def definition(self):
        packet = self.packet()
        claim = next(c for c in packet['claims'] if c['id']=='c4')
        return next(f['text'] for f in packet['fragments'] if f['id']==claim['definition']['text_ref'])

    def test_hidden_legacy_question_cannot_certify_a_visible_option(self):
        self.batch['records'].pop()
        claim = self.batch['records'][-2]
        claim.update(freshness='current',verification='verified',
                     check=dict(subject='widget',method='read',at='2026-10-26T12:00:00Z',scope='web'))
        question = self.batch['questions'].pop()
        self.apply()
        row = dict(text=self.definition(),claim_ids=['c4'],status='fact',evidence=['e4'],
                   uncertainties=[],limitations=claim['limitations'])
        req = dict(context=self.req,conclusions=[row])
        self.assertTrue(context.check_answer(self.ctx,req)['valid'])
        (self.root/self.proof['path']).write_text('private')
        other = dict(claim,id='c6',evidence=['raw'])
        question.update(options=['c4','c6'])
        self.batch.update(records=[self.proof,other],questions=[question],additions=[],
                          group_id='private',expected=workspace.revision(self.ctx))
        writer.apply(self.ctx,self.batch)
        self.assertTrue(self.packet()['questions'])
        with self.assertRaises(records.SchemaError):
            context.check_answer(self.ctx,req)
        with paths.Access(self.root,rights(share=['inputs/sources.md','product/'],state='read')) as limited:
            self.assertFalse(self.packet(limited)['questions'])
            with self.assertRaises(records.SchemaError):
                context.check_answer(limited,req)
            row['status'] = 'conditional'
            self.assertTrue(context.check_answer(limited,req)['valid'])

        # A narrower approved plan restores ctx.full without resolving the dispute.
        narrow = approval() | dict(run_id='narrow')
        narrow['plan']['read'] = ['inputs/sources.md','product/']
        workspace.approve(self.ctx,signed_plan(self.ctx,narrow))
        self.assertTrue(self.ctx.full)
        self.assertFalse(self.packet()['questions'])
        row['status'] = 'fact'
        with self.assertRaises(records.SchemaError) as denied:
            context.check_answer(self.ctx,req)
        self.assertEqual(denied.exception.detail['pointer'],'/conclusions/0/status')
        for hidden in ('q1','c6','raw',question['impact']):
            self.assertNotIn(hidden,str(denied.exception.detail))
        row['status'] = 'conditional'
        self.assertTrue(context.check_answer(self.ctx,req)['valid'])

    def test_answer(self):
        self.apply()
        p = self.packet()
        row = dict(text=self.definition(),claim_ids=['c4'],status='conditional',
                   evidence=['e4'],uncertainties=['gap'],limitations=[
                       *p['claims'][0]['limitations'],p['questions'][0]['impact'],
                       self.u['impact'],self.u['missing_proof']])
        def check(**changes):
            return context.check_answer(self.ctx,dict(context=self.req,conclusions=[row | changes]))
        self.assertTrue(check()['valid'])
        for change in [dict(text='Verified option'),dict(status='fact'),dict(uncertainties=[]),dict(evidence=[]),
                       dict(limitations=[]),dict(claim_ids=['missing'])]:
            with self.subTest(change=change),self.assertRaises(records.SchemaError):
                check(**change)
