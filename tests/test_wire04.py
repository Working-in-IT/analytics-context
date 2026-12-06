"""Public checks for search and both representations of levelled knowledge."""
import unittest
from tests.test_cli import Wire, ASK, EX
from tools.check_store import parse_markdown


class PublicKnowledge(Wire, unittest.TestCase):
    def test_new_terms_reachable_and_packet_roundtrips(self):
        from copy import deepcopy
        self.call('inspect',EX[1])
        self.approve(EX[2])
        batch = deepcopy(EX[4]) | self.version()
        claim = next(r for r in batch['records'] if r['id']=='c4')
        claim['knowledge'] = [dict(level='derived',text='Уникальныймаркер',
                                   reasoning='Проверкаследствия',evidence=['e4'])]
        self.call('apply',batch)
        for cache in (False,True):
            if cache:
                self.call('rebuild',dict(run_id='idx') | self.version())
            for term in ('Уникальныймаркер','Проверкаследствия'):
                hits=self.call('search',dict(query=term,scope='web'))['candidates']
                self.assertIn('c4',[r['id'] for r in hits])
        data=self.call('assemble',ASK|dict(ids=['c4']),code=3)
        self.assertEqual(parse_markdown(data['markdown']),data['packet'])
        self.assertIn('derived',[x['level'] for x in data['packet']['knowledge']])
