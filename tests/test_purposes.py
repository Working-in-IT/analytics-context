import unittest

from ac.context import packet_for
from tests.test_cli import ASK, EX, Wire
from tools.check_store import parse_markdown


class Purposes(Wire, unittest.TestCase):
    def prepare(self):
        self.blind()
        self.fixture('reveal')
        self.call('apply', EX[5] | self.version())
        return EX[6] | self.version()

    def test_discover_select_and_revoke(self):
        req = self.prepare() | dict(purpose_aliases=['Сводка W1', 'недельный отчёт'])
        result = self.call('resolve', req)
        self.assertEqual(result['purpose_id'], self.call('resolve', req)['purpose_id'])
        bare = dict(ASK)
        del bare['applies_to']
        data = self.call('assemble', bare, 3)
        self.assertEqual(parse_markdown(data['markdown']), data['packet'])
        self.assertFalse(data['packet']['decisions'])
        self.assertEqual(data['packet']['purposes'], [dict(id=result['purpose_id'],
            label=ASK['applies_to'], aliases=req['purpose_aliases'], question_id=req['question_id'])])
        by_id = bare | dict(purpose_id=result['purpose_id'])
        for query in (by_id, ASK, ASK | dict(applies_to='  НЕДЕЛЬНЫЙ  ОТЧЕ\u0308Т '),
                      ASK | dict(applies_to='сводка\tW1')):
            data = self.call('assemble', query)
            self.assertEqual(parse_markdown(data['markdown']), data['packet'])
            self.assertEqual(data['packet']['decisions'][0]['id'], result['decision_id'])
        self.call('assemble', by_id | ASK, 2)
        for text in ('Сводка', 'Сводка W2', 'Сводка W-1', 'недельный отчет', 'Сводка W1 за 2027'):
            self.assertFalse(self.call('assemble', ASK | dict(applies_to=text), 3)['packet']['decisions'])
        for right in ('read','share'):
            original = self.access[right]
            self.access[right] = ['product/','inputs/sources.md']
            data = self.call('assemble', bare, 3)
            self.assertNotIn('Сводка W1', str(data))
            self.assertNotIn(result['purpose_id'], str(data))
            self.assertFalse(self.call('assemble', by_id, 3)['packet']['decisions'])
            self.access[right] = original
        source = self.root/'inputs/owner.md'
        source.chmod(0o600)
        source.write_text('## Changed evidence\n')
        self.assertFalse(self.call('assemble', by_id, 3)['packet']['decisions'])

    def test_validate_names_and_block_replacement(self):
        req = self.prepare()
        for names in ('alias', [' '], ['A',' a '], [ASK['applies_to'].upper()]):
            self.call('resolve', req | dict(purpose_aliases=names), 2)
        self.call('resolve', req | dict(purpose_aliases=['Сводка']))
        for use in (' СВОДКА ', ASK['applies_to'].upper()):
            self.call('resolve', req | self.version() | dict(group_id='other', applies_to=use,
                      rule=req['rule'] | dict(id='other')), 3)


class Legacy(unittest.TestCase):
    def test_distinct_legacy_labels_require_explicit_id(self):
        rows = dict(q=dict(kind='question',id='q'))
        for name, label in [('a','Weekly'), ('b','WEEKLY')]:
            rows[name] = dict(id=name,kind='decision',question_id='q',rule_id='r'+name,
                              applies_to=label,confirmation=dict(text='ok'),evidence=[])
            rows['r'+name] = dict(id='r'+name,kind='claim',applies_to=label,value=name)
        p = packet_for(rows,'web','Q','Weekly',{},None)['packet']
        self.assertIn('ambiguous_purpose',p['issues'])
        self.assertFalse(p['decisions'])
        self.assertFalse(p['claims'])
        key = p['purposes'][0]['id']
        selected = packet_for(rows,'web','Q','',{},None,purpose_id=key)['packet']
        self.assertEqual([d['id'] for d in selected['decisions']],['a'])
        self.assertFalse(packet_for(rows,'app','Q','',{},None,purpose_id=key)['packet']['decisions'])

    def test_alias_is_local_to_its_decision(self):
        rows = {}
        for i in ('a','b'):
            rows[i] = dict(id=i,kind='decision',question_id='q'+i,rule_id='r'+i,
                           applies_to='Weekly',confirmation=dict(text='ok'),evidence=[])
            rows['q'+i] = dict(kind='question',id='q'+i)
            rows['r'+i] = dict(id='r'+i,kind='claim',applies_to='Weekly',value=i)
        rows['a']['purpose_aliases'] = ['W1']
        p = packet_for(rows,'web','Q','W1',{},None)['packet']
        self.assertEqual([d['id'] for d in p['decisions']],['a'])
        self.assertEqual([q['id'] for q in p['questions']],['qb'])
        rows['b'].update(applies_to='Other',purpose_aliases=['w1'])
        rows['rb']['applies_to'] = 'Other'
        for stale in (False,True):
            if stale:
                rows['b']['freshness'] = 'stale'
            p = packet_for(rows,'web','Q','W1',{},None)['packet']
            self.assertIn('ambiguous_purpose',p['issues'])
            self.assertFalse(p['decisions'])
