"""Public diagnostics describe only submitted structure, never workspace content."""
import json
import unittest
from copy import deepcopy

from tests.test_cli import ASK, EX, Wire


class Diagnostics(Wire, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.approve(EX[2])
        self.batch = deepcopy(EX[4]) | self.version()
        self.claim = self.batch['records'][5]

    def hint(self, pointer, expected, op='validate'):
        self.call(op, self.batch, 2)
        self.assertEqual(self.response['status'], 'invalid')
        reason, detail = self.response['issues']
        self.assertEqual(reason, 'invalid')
        self.assertEqual(detail['pointer'], pointer)
        self.assertIn(expected, detail['expected'])
        self.assertNotIn('PRIVATE', str(self.response))

    def test_literal_in_collect(self):
        del self.claim['object']
        self.claim['value'] = 'PRIVATE'
        for op in ('validate', 'apply'):
            self.hint('/records/5/value', 'object ID', op)
            self.assertIn('resolve', self.response['issues'][1]['expected'])

    def test_static_paths_only(self):
        self.claim['PRIVATE/~'] = 'PRIVATE'
        self.hint('/records/5', 'object')
        del self.claim['PRIVATE/~']
        for field, wrong, expected in [('object', {}, 'object ID'), ('approval', 'PRIVATE', 'pending'),
                                       ('definition', 'PRIVATE', 'path'), ('evidence', {}, 'array')]:
            with self.subTest(field=field):
                original = self.claim[field]
                self.claim[field] = wrong
                self.hint('/records/5/' + field, expected)
                self.claim[field] = original
        self.batch['questions'][0]['options'] = ['PRIVATE/']
        self.hint('/questions/0/options/0', 'ID')

    def test_optional_coverage_roundtrip_and_exact_shape(self):
        self.call('validate', self.batch)
        coverage = dict(unit='week', supports='weekly total', cannot_verify='individual orders')
        for value, suffix, expected in [(None, '', 'unit'), (coverage | {'PRIVATE': 1}, '', 'supports'),
                                        ({'unit':'week'}, '', 'supports'),
                                        (coverage | {'unit':' '}, '/unit', 'string'),
                                        (coverage | {'supports':[]}, '/supports', 'string')]:
            self.claim['coverage'] = value
            self.hint('/records/5/coverage' + suffix, expected)
        self.claim['coverage'] = coverage
        self.call('validate', self.batch)
        self.call('apply', self.batch)
        claims = self.call('assemble', ASK, 3)['packet']['claims']
        saved = next(row for row in claims if row['id'] == self.claim['id'])
        self.assertEqual(saved['coverage'], coverage)

    def test_denied_and_duplicate_stay_generic(self):
        token = json.dumps(self.claim['object'])
        raw = json.dumps(dict(v=1, access=self.access) | self.batch)
        raw = raw.replace('"object": ' + token, '"object":"PRIVATE","object":' + token, 1)
        self.call('validate', code=2, raw=raw)
        self.assertEqual(self.response['issues'], ['invalid'])
        self.claim['value'] = 'PRIVATE'
        self.access.update(write=[], state='read')
        self.call('validate', self.batch, 2)
        self.assertEqual(self.response['issues'], ['denied'])
