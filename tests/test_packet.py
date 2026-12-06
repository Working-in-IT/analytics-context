"""Packet references depend only on visible, exact text."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from ac.context import packet_for
from tools.check_store import parse_markdown


class Packet(unittest.TestCase):
    def setUp(self):
        self.text = '## Правило\r\n' + 'Точная формула  \r\n'*80
        self.key = sha256(self.text.encode()).hexdigest()
        self.rows = {}
        for i in ('a-1','b-2'):
            loc = dict(path=i+'.md',section='## Правило',read_at=i,fragment_sha256=self.key,
                       sha256='b'*64,text=self.text)
            self.rows[i] = dict(kind='claim',id=i,definition=loc,limitations=['Оговорка '+i],
                                coverage=dict(unit='day',supports='days',cannot_verify='events'))

    def build(self,limit=None,notes=None):
        return packet_for(self.rows,'scope','question','',notes or {},limit)

    def test_exact_once_and_lossless(self):
        original = deepcopy(self.rows)
        data = self.build()
        p = data['packet']
        self.assertEqual(self.rows,original)
        self.assertEqual(parse_markdown(data['markdown']),p)
        self.assertEqual(p['fragments'],[dict(id=self.key,text=self.text)])
        for form in (json.dumps(p,ensure_ascii=False),data['markdown']):
            self.assertEqual(form.count(json.dumps(self.text,ensure_ascii=False)),1)
        for claim in p['claims']:
            loc = claim['definition'].copy()
            self.assertEqual(loc.pop('text_ref'),self.key)
            loc['text'] = p['fragments'][0]['text']
            old = original[claim['id']]
            self.assertEqual(loc,old['definition'])
            for key in ('coverage','limitations'):
                self.assertEqual(claim[key],old[key])
        del self.rows['a-1']
        self.assertEqual(self.build()['packet']['fragments'],p['fragments'])

    def test_unavailable_text_never_gets_reference_even_with_identical_hash(self):
        self.rows['a-1'].update(freshness='stale',definition=dict(fragment_sha256=self.key))
        self.rows['b-2']['definition'] = dict(fragment_sha256=self.key,text=self.text)
        p = self.build()['packet']
        self.assertEqual(p['claims'][0]['definition'],dict(fragment_sha256=self.key))
        self.assertIn('recheck:a-1',p['issues'])
        self.assertEqual(p['claims'][1]['definition'],dict(fragment_sha256=self.key,text_ref=self.key))
        del self.rows['b-2']
        data = self.build()
        self.assertEqual(data['packet']['fragments'],[])
        self.assertEqual(parse_markdown(data['markdown']),data['packet'])

    def test_budget_counts_compact_form_and_drops_notes_before_claims(self):
        n = len(self.build()['markdown'])
        fits = self.build(n,{'a-1':'optional'})
        self.assertEqual(len(fits['markdown']),n)
        self.assertNotIn('agent_note',fits['packet']['claims'][0])
        self.assertTrue(fits['packet']['fragments'])
        small = self.build(n-1)
        self.assertIn('increase_limit',small['_issues'])
        self.assertFalse(small['packet']['claims'])
        self.assertFalse(small['packet']['fragments'])
