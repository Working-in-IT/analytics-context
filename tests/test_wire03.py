"""Cross the installed CLI boundary for discovery, guarded delivery and checking."""
import unittest
from tools.check_store import parse_markdown
from tests.test_cli import Wire, ASK


class PublicConditions(Wire, unittest.TestCase):
    def test_condition_survives_markdown_and_check(self):
        self.blind()
        req = dict(run_id='extra', group_id='gap', additions=[], questions=[], records=[
            dict(kind='uncertainty', id='boundary', scope='web', condition='Exact boundary',
                 evidence=['e4'], alternatives=[], impact='Counts differ',
                 missing_proof='Read predicate', depends_on=['c4'])]) | self.version()
        self.call('apply', req)
        scope = next(r for r in self.call('scopes')['scopes'] if r['label']=='web')
        ctx = ASK | dict(ids=['c4'],scope=scope['id'])
        data = self.call('assemble',ctx,code=3)
        packet = data['packet']
        self.assertEqual(parse_markdown(data['markdown']),packet)
        self.assertEqual(packet['uncertainties'][0]['status'],'open')
        claim = next(c for c in packet['claims'] if c['id']=='c4')
        limits = [*claim['limitations'],'Counts differ','Read predicate']
        limits += [q['impact'] for q in packet['questions'] if 'c4' in q['options']]
        text = next(f['text'] for f in packet['fragments'] if f['id']==claim['definition']['text_ref'])
        row = dict(text=text,claim_ids=['c4'],evidence=['e4'],
                   status='unknown',uncertainties=['boundary'],limitations=limits)
        body = dict(context=ctx,conclusions=[row])
        self.assertTrue(self.call('check-answer',body)['semantic_review_required'])
        row['status']='fact'
        self.call('check-answer',body,code=2)
