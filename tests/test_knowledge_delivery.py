"""Knowledge is projected and rechecked against today's authorized packet."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from ac import context, paths, records, workspace, writer
from tests.support import approved, proposal, rights
from tests.test_cli import ASK, Wire
from tools.check_store import parse_markdown


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()/'store'
        self.ctx = self.enterContext(approved(self.root))
        self.batch = proposal(self.root)
        self.claim = self.batch['records'][-2]
        self.claim.update(origin='code',freshness='current',verification='verified',
            check=dict(subject='widget',method='read',at='2026-10-26T12:00:00Z',scope='web'),knowledge=[
            dict(level='stated',text='Weekly sums',reasoning='Formula in widget',evidence=['e4']),
            dict(level='derived',text='Equal order weights',reasoning='Ratio of sums',evidence=['e4']),
            dict(level='implemented',text='Widget uses sums',reasoning='Read expression',evidence=['e4'])])
        self.req = ASK | dict(ids=['c4'])

    def packet(self,ctx=None):
        return context.assemble(ctx or self.ctx,self.req)['packet']

    def check(self,*items):
        return context.check_answer(self.ctx,dict(context=self.req,conclusions=list(items)))

    def test_exact_text_and_limits_are_bound_to_one_active_entry(self):
        # Correct metadata alone let misleading_words through the 0.4 gate.
        self.batch['questions'] = []
        self.claim['knowledge'][1]['text'] = 'Include payments before 24 hours.\nAt exactly 24 hours, exclude them.'
        self.claim['knowledge'].append(dict(level='derived',text='All orders have equal weight.',
            reasoning='Ratio of sums',evidence=['e4']))
        writer.apply(self.ctx,self.batch)
        a,b = [k for k in self.packet()['knowledge'] if k['level']=='derived']
        row = dict(text=a['text'],level='derived',knowledge_ids=[a['id']],claim_ids=['c4'],
                   uncertainties=[],status='conditional',evidence=['e4'],limitations=self.claim['limitations'])
        separate = row | dict(text=b['text'],knowledge_ids=[b['id']])
        result = self.check(row,separate)
        self.assertEqual(result['text_match'],'exact')
        self.assertTrue(result['semantic_review_required'])
        for text in ('All rules are already approved for every report.',
                     a['text'].replace('exclude','include'), a['text'].replace('24','48'),
                     'Count payments strictly before 24 hours.', a['text'].splitlines()[0],
                     a['text']+' This is proven.', b['text']):
            with self.subTest(text=text),self.assertRaises(records.SchemaError) as error:
                self.check(row | dict(text=text))
            self.assertEqual(error.exception.detail['pointer'],'/conclusions/0/text')
            self.assertNotIn(a['text'],str(error.exception.detail))
        for changes in (dict(knowledge_ids=[a['id'],b['id']]),
                        dict(limitations=row['limitations']+['Everything is confirmed.'])):
            with self.subTest(changes=changes),self.assertRaises(records.SchemaError):
                self.check(row | changes)

    def test_levels_and_omissions(self):
        writer.apply(self.ctx,self.batch)
        packet = self.packet()
        self.assertEqual(parse_markdown(context.markdown(packet)),packet)
        self.assertIn('## Basis for conclusions',context.markdown(packet))
        levels = {r['level']:r for r in packet['knowledge']}
        self.assertEqual(set(levels),{'stated','derived','implemented','unknown'})
        self.assertEqual(len({r['id'] for r in levels.values()}),4)
        self.assertEqual(packet['knowledge'],self.packet()['knowledge'])
        self.assertEqual(levels['unknown']['source_id'],'q1')
        row = dict(text=levels['derived']['text'],claim_ids=['c4'],evidence=['e4'],
                   uncertainties=[],status='conditional',level='derived',knowledge_ids=[levels['derived']['id']],
                   limitations=self.claim['limitations']+[packet['questions'][0]['impact']])
        self.assertTrue(self.check(row)['semantic_review_required'])
        for changes in [dict(level='implemented'),dict(level='approved'),dict(status='fact'),
                        dict(status='unknown'),dict(knowledge_ids=[]),dict(knowledge_ids=['hidden']),
                        dict(knowledge_ids=[levels['implemented']['id']]),dict(claim_ids=['c5'])]:
            with self.subTest(changes=changes),self.assertRaises(records.SchemaError):
                self.check(row | changes)
        legacy = deepcopy(row)
        del legacy['knowledge_ids'],legacy['level']
        with self.assertRaises(records.SchemaError):
            self.check(legacy)
        unknown = row | dict(text=levels['unknown']['text'],level='unknown',status='unknown',
                             claim_ids=['c4','c5'],knowledge_ids=[levels['unknown']['id']],
                             evidence=['e4','e5'],limitations=row['limitations']+packet['claims'][1]['limitations'])
        self.assertTrue(self.check(row,unknown)['valid'])
        with self.assertRaises(records.SchemaError):
            self.check(unknown)
        self.req = ASK
        with self.assertRaises(records.SchemaError):
            self.check(unknown)
        self.assertTrue(self.check(row,unknown)['valid'])
        file = self.root/'inputs/sources.md'
        file.chmod(0o600)
        file.write_text('changed')
        self.assertFalse(any(r['level']!='unknown' for r in self.packet().get('knowledge',[])))
        with self.assertRaises(records.SchemaError):
            self.check(row)

        expired, = [k for k in self.packet()['knowledge'] if k['source_id']=='c4']
        self.assertEqual(expired['level'],'unknown')
        unavailable = row | dict(text=expired['text'],level='unknown',status='unknown',
                                 knowledge_ids=[expired['id']])
        self.assertTrue(self.check(unavailable)['valid'])
        with self.assertRaises(records.SchemaError):
            self.check(unavailable | dict(level='derived',status='conditional'))

    def test_refuted_without_other_questions(self):
        self.batch['questions'] = []
        self.claim.update(verification='refuted')
        self.claim['knowledge'].pop()
        writer.apply(self.ctx,self.batch)
        entry, = self.packet()['knowledge']
        self.assertEqual(entry['level'],'unknown')
        row = dict(text=entry['text'],claim_ids=['c4'],level='unknown',knowledge_ids=[entry['id']],
                   status='unknown',uncertainties=[],evidence=['e4'],limitations=self.claim['limitations'])
        self.assertTrue(self.check(row)['valid'])
        with self.assertRaises(records.SchemaError):
            self.check(row | dict(status='fact'))

    def test_only_visible_current_closure_can_supply_implementation(self):
        self.batch['records'].append(dict(kind='uncertainty',id='gap',scope='web',depends_on=['c4'],
            condition='Raw IDs',alternatives=[],evidence=['e4'],impact='Duplicates',missing_proof='Read raw IDs'))
        writer.apply(self.ctx,self.batch)
        file = self.root/'inputs/raw.csv'
        file.write_text('id\n1')
        proof = dict(id='raw',kind='evidence',path='inputs/raw.csv')
        update = dict(id='done',kind='uncertainty_update',scope='web',uncertainty_id='gap',
                      previous='gap',status='closed',evidence=['raw'],text='Retries deduplicated',
                      level='implemented',reasoning='Checked raw IDs',origin='observed',
                      check=dict(subject='IDs',method='read',at='2026-10-26T12:00:00Z',scope='web'))
        writer.apply(self.ctx,self.batch | dict(records=[proof,update],questions=[],additions=[],
                     group_id='proof',expected=workspace.revision(self.ctx)))
        current = self.packet()
        closure, = [r for r in current['knowledge'] if r['source_id']=='done']
        row = dict(text=closure['text'],claim_ids=['c4'],level='implemented',knowledge_ids=[closure['id']],
                   status='conditional',uncertainties=[],evidence=['e4','raw'],
                   limitations=self.claim['limitations']+[current['questions'][0]['impact']])
        self.assertTrue(self.check(row)['valid'])
        with paths.Access(self.root,rights(share=['inputs/sources.md','product/'],state='read')) as limited:
            packet = self.packet(limited)
            self.assertNotIn('Retries deduplicated',str(packet))
            self.assertIn('gap',[r['source_id'] for r in packet['knowledge'] if r['level']=='unknown'])
        file.write_text('changed')
        self.assertNotIn('done',[r['source_id'] for r in self.packet()['knowledge']])
        with self.assertRaises(records.SchemaError) as error:
            self.check(row)
        self.assertEqual(error.exception.detail['pointer'],'/conclusions/0/knowledge_ids')


class Owner(Wire,unittest.TestCase):
    def test_approval_is_scoped_to_the_rule(self):
        self.blind()
        self.owner()
        p = self.call('assemble',ASK)['packet']
        entry, = [r for r in p['knowledge'] if r['level']=='approved']
        rule = next(c for c in p['claims'] if c['approval']=='confirmed')
        self.assertEqual(entry['claim_ids'],[rule['id']])
        self.assertEqual(entry['text'],rule['value'])
        row = dict(text=entry['text'],claim_ids=[rule['id']],evidence=rule['evidence'],status='fact',
                   uncertainties=[],limitations=rule['limitations'],level='approved',knowledge_ids=[entry['id']])
        self.call('check-answer',dict(context=ASK,conclusions=[row]))
        self.call('check-answer',dict(context=ASK,conclusions=[row | dict(text='Opposite rule')]),2)
        self.call('check-answer',dict(context=ASK,conclusions=[row | dict(level='implemented')]),2)
        other = self.call('assemble',ASK | dict(applies_to='other'),3)['packet']
        self.assertNotIn('approved',[r['level'] for r in other.get('knowledge',[])])
