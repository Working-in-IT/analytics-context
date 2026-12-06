import unittest

from tests.test_cli import ASK, EX, Wire


class Decisions(Wire, unittest.TestCase):
    def test_open_before_owner(self):
        self.blind()
        self.assertEqual(self.call('pending')['questions'][0]['options'],['c4','c5'])

    def test_document_is_not_user_approval(self):
        self.blind()
        self.fixture('reveal')
        self.call('apply',EX[5]|self.version())
        req = EX[6]|self.version()
        self.call('resolve',req|dict(confirmation={}),2)
        self.assertTrue(self.call('pending')['questions'])
        self.assertFalse(self.call('assemble',ASK,3)['packet']['decisions'])

    def test_scoped_decision_preserves_sql(self):
        self.blind()
        self.owner()
        self.assertFalse(self.call('pending')['questions'])
        packet = self.call('assemble',ASK)['packet']
        self.assertEqual({r['id'] for r in packet['claims']},{'c4','c5','rule.weekly.weight'})
        self.assertEqual(packet['decisions'][0]['choice'],'c4')

    def test_stale_decision_conflicts(self):
        self.blind()
        self.fixture('reveal')
        self.call('apply',EX[5]|self.version())
        req = EX[6]|self.version()
        with (self.root/'product/metrics.md').open('a') as f:
            f.write('\n## Another note\n')
        self.call('resolve',req,3)
        self.assertTrue(self.call('pending')['questions'])

    def proposed_rule(self):
        self.blind()
        self.fixture('reveal')
        self.call('apply',EX[5]|self.version())
        req = EX[6]|self.version()
        req['rule_evidence'] = req.pop('evidence')
        return req

    def test_mixed_rule_requires_review_without_writes(self):
        req = self.proposed_rule()
        base = req.copy()
        del base['rule_evidence']
        before = self.snapshot()
        for field in ('evidence','rule_evidence'):
            self.call('resolve',base|{field:['e6','e4']},2)
            self.assertEqual(self.response['issues'][1]['pointer'],'/'+field)
        self.call('resolve',req|dict(evidence=['e6']),2)
        self.assertEqual(self.snapshot(),before)
        self.assertTrue(self.call('pending')['questions'])

    def test_revoked_or_changed_owner_source_reopens_question(self):
        req = self.proposed_rule()
        self.call('resolve',req)
        for right in ('read','share'):
            original = self.access[right]
            self.access[right] = ['product/','inputs/sources.md']
            data = self.call('assemble',ASK,3)
            self.assertFalse(data['packet']['decisions'])
            self.assertNotIn(req['rule']['id'],str(data))
            self.assertTrue(self.call('pending')['questions'])
            self.access[right] = original
        source = self.root/'inputs/owner.md'
        source.chmod(0o600)
        source.write_text('## Evidence withdrawn\n')
        self.assertFalse(self.call('assemble',ASK,3)['packet']['decisions'])
        self.assertTrue(self.call('pending')['questions'])

    def test_rule_survives_widget_change(self):
        req = self.proposed_rule()
        self.call('resolve',req)
        self.call('resolve',req)
        self.assertEqual(self.response['status'],'unchanged')
        source = self.root/'inputs/sources.md'
        source.chmod(0o600)
        source.write_text(source.read_text().replace('The page selects web','Filter changed'))
        packet = self.call('assemble',ASK,3)['packet']
        self.assertTrue(packet['decisions'])
        self.assertFalse(self.call('pending')['questions'])
        self.assertEqual(packet['decisions'][0]['evidence'],['e6'])
        self.assertIn('recheck:c4',packet['issues'])
        statuses = {r['id']:r['freshness'] for r in packet['claims']}
        self.assertEqual(statuses['c4'],'stale')
        self.assertNotEqual(statuses['c5'],'stale')
        self.assertNotEqual(statuses['rule.weekly.weight'],'stale')

    def test_stale_rule_cannot_be_silently_replaced(self):
        self.blind()
        self.owner()
        source = self.root/'inputs/owner.md'
        original = source.read_bytes()
        source.chmod(0o600)
        source.write_text('## Other evidence\n')
        replacement = self.choice | self.version() | dict(group_id='replace',choice='c5',evidence=[],
            rule=self.choice['rule'] | dict(id='alternate',value='Give each day equal weight'))
        self.call('resolve',replacement,3)
        source.write_bytes(original)
        self.assertEqual(len(self.call('assemble',ASK)['packet']['decisions']),1)

    def test_ambiguous_existing_decisions_fail_closed(self):
        from ac.context import packet_for
        rows = {i:dict(kind='decision',id=i,question_id='q',rule_id='r',applies_to='weekly')
                for i in ('first','second')}
        rows.update(q=dict(kind='question',id='q'),r=dict(kind='claim',id='r',applies_to='weekly'))
        data = packet_for(rows,'web','Which should we choose?','weekly',{},None)
        self.assertFalse(data['packet']['decisions'])
        self.assertFalse(data['packet']['claims'])
        self.assertIn('q',data['_issues'])
