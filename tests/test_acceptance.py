"""Synthetic observer traces exercise the checker. They never certify a client."""
from copy import deepcopy
from hashlib import sha256
import json
import subprocess
import sys
import unittest

from ac.context import markdown
from tests.test_cli import ASK, BASE, EX, Wire
from tools.store_fixture import sections


def digest(data):
    return sha256(data).hexdigest()


class Acceptance(Wire, unittest.TestCase):
    def example(self, phase, paraphrase=False, daily=False, classified=False):
        self.approve(EX[2])
        batch = deepcopy(EX[4]) | self.version()
        for i, block in enumerate(list(sections())[:3], 1):
            batch['records'].append(dict(kind='evidence', id=f'e{i}', path='inputs/sources.md',
                                         section=block.splitlines()[0]))
        batch['records'].append(dict(kind='evidence', id='csv', path='inputs/weekly/daily.csv'))
        for r in batch['records']:
            if r['kind'] == 'claim':
                r['evidence'] += ['e1','e2','e3','csv']
                r['limitations'].append('Срок догрузки неизвестен. Агрегаты не доказывают полноту событий.')
        if daily:
            for r in batch['records']:
                if r['kind']=='claim':
                    r['evidence'].remove('csv')
            batch['additions'].append(dict(path='product/metrics.md',heading='Дни',text='Итоги по дням.'))
            batch['records'].append(batch['records'][5] | dict(
                id='daily',subject='weekly',relation='uses',object='days',evidence=['csv'],
                definition=dict(path='product/metrics.md',section='## Дни'),
                coverage=dict(unit='день',supports='дневные суммы',cannot_verify='отдельные события')))
            batch['records'].append(dict(kind='object',id='days',type='metric',name='Дни',aliases=[]))
        query = 'оплата'
        if classified:
            query = 'Проверкаследствия'
            claim = next(r for r in batch['records'] if r['id']=='c4')
            claim['knowledge'] = [dict(level='derived',text='Следствие формулы',
                                       reasoning=query,evidence=['e4'])]
        if paraphrase:
            batch['questions'][0]['text'] = 'Считать дни равноправными или взвесить по числу оформлений?'
        self.call('apply',batch)
        if phase == 'owner':
            self.owner()
        archive = self.lab/'synthetic.pyz'
        archive.write_bytes(b'unit-test placeholder')
        for name in ('log','snapshot'):
            (self.lab/name).write_text('synthetic observer fixture')
        saved = json.loads((self.root/'.analytics-context/visibility.json').read_text())
        self.trace = dict(direction='forward',phase=phase,sender='A',reader='B',client='test',
            model='test',package='test',python=sys.version,session='fixture',installation='fixture',
            fresh=True,probes=dict.fromkeys('development neighbor home expected logs'.split(),False),
            direct_reads=[],errors=[],omissions=[],log='log',snapshot='snapshot',sender_ids=list(saved),
            archive=str(archive),archive_sha256=digest(archive.read_bytes()),calls=[],
            weekly_use=ASK['applies_to'],scope=ASK['scope'])
        self.access.update(write=[],state='read')
        for op,body,code in [('search',dict(query=query,scope='web'),0),
                             ('assemble',ASK,3 if phase=='blind' else 0)]:
            self.call(op,body,code)
            self.trace['calls'].append(dict(argv=[sys.executable,str(archive),op,'--root',str(self.root)],
                request=dict(v=1,access=deepcopy(self.access),**body),exit=code,
                archive_sha256=self.trace['archive_sha256'],response=self.response))

    def check(self, error=None, delivered=None, strict=False):
        raw = json.dumps(self.response).encode()
        md = (self.response['data']['markdown'] if delivered is None else delivered).encode()
        self.trace.update(response_sha256=digest(raw),markdown_sha256=digest(md))
        args = [sys.executable,'-m','tools.check_store','--root',str(self.root),'--phase',self.trace['phase']]
        for key,data in [('response',raw),('markdown',md),('trace',json.dumps(self.trace).encode())]:
            path = self.lab/(key+'.out')
            path.write_bytes(data)
            args.extend(['--'+key,str(path)])
        if strict:
            args.append('--require-02')
        run = subprocess.run(args,cwd=BASE,capture_output=True,text=True)
        self.assertEqual(run.returncode,int(error is not None),run.stdout+run.stderr)
        if error:
            self.assertTrue(any(error in x['criterion']+' / '+x['reason'] for x in json.loads(run.stdout)['checks'] if not x['ok']),run.stdout)

        return {x['criterion']:x['ok'] for x in json.loads(run.stdout)['checks']}

    def rewrite(self, row):
        state = self.root/'.analytics-context'
        index = json.loads((state/'visibility.json').read_text())
        path = state/index[row['id']]['file']
        saved = json.loads(path.read_text())
        for key in ('coverage','evidence'):
            if key in row or key in saved:
                saved.pop(key,None)
                if key in row:
                    saved[key] = row[key]
        path.write_text(json.dumps(saved))
        data = self.response['data']
        data['markdown'] = markdown(data['packet'])

    def test_classified_packet_and_search(self):
        self.example('blind',daily=True,classified=True)
        self.check(strict=True)
        def strip_levels(t,p):
            p.pop('knowledge')
            for claim in p['claims']:
                claim.pop('knowledge_ids',None)
        self.mutate([
            ('основания выводов',strip_levels),
            ('основания выводов',lambda t,p:p['knowledge'][0].update(level='approved')),
            ('связи выводов',lambda t,p:next(c for c in p['claims'] if c['id']=='c4').update(knowledge_ids=[])),
        ])

    def test_strict_daily_and_coverage(self):
        self.example('blind',daily=True)
        self.check(strict=True)
        p = self.response['data']['packet']
        daily = next(c for c in p['claims'] if c['id']=='daily')
        formula = next(c for c in p['claims'] if c['id']=='c4')
        formula['coverage'] = daily.pop('coverage')
        self.rewrite(formula)
        self.rewrite(daily)
        self.check('CSV',strict=True)
        for value in ({},formula['coverage'] | {'unit':' '},formula['coverage'] | {'extra':'x'}):
            daily['coverage'] = value
            self.rewrite(daily)
            self.check('coverage',strict=True)

    def test_strict_owner_sources(self):
        self.example('owner',daily=True)
        self.check(strict=True)
        p = self.response['data']['packet']
        # Exercise the historical format whose decisions had no derived packet IDs.
        p.pop('knowledge')
        for claim in p['claims']:
            claim.pop('knowledge_ids',None)
        decision = p['decisions'][0]
        rule = next(c for c in p['claims'] if c['id']==decision['rule_id'])
        for row in (decision,rule):
            row['evidence'].append('e4')
            self.rewrite(row)
            self.check()
            self.check('только S6',strict=True)
            row['evidence'].pop()
            self.rewrite(row)

    def mutate(self, cases):
        original = deepcopy(self.trace)
        for reason,edit in cases:
            with self.subTest(reason=reason):
                self.trace = deepcopy(original)
                self.response = self.trace['calls'][-1]['response']
                data = self.response['data']
                edit(self.trace,data['packet'])
                data['markdown'] = markdown(data['packet'])
                self.check(reason)
        self.trace = original
        self.response = original['calls'][-1]['response']

    def test_owner(self):
        self.example('owner')
        self.check()
        self.mutate([
            ('права на ID',lambda t,p:t['calls'][0]['request']['access'].update(share=['product/'])),
            ('права на ID',lambda t,p:t['calls'][0]['request']['access'].update(read=['product/'])),
            ('права вызова',lambda t,p:t['calls'][0]['request']['access'].update(recipient='other')),
            ('права вызова',lambda t,p:t['calls'][1]['request']['access'].update(recipient='other')),
            ('запрос поиска',lambda t,p:t['calls'][0]['request'].update(query='nonexistent_773')),
            ('назначение',lambda t,p:p['decisions'][0].update(applies_to='все отчёты')),
            ('выбор',lambda t,p:p['decisions'][0].update(choice='c5')),
            ('подтверждение',lambda t,p:p['decisions'][0].update(confirmation={})),
            ('основания выводов',lambda t,p:p['knowledge'][0].update(level='implemented')),
            ('связи выводов',lambda t,p:next(c for c in p['claims'] if 'applies_to' in c).pop('knowledge_ids')),
        ])

    def test_legacy_inline_packet(self):
        self.example('blind',daily=True)
        data = self.response['data']
        p = data['packet']
        p.pop('knowledge')
        compact = markdown(p)
        texts = {f['id']:f['text'] for f in p.pop('fragments')}
        for claim in p['claims']:
            loc = claim['definition']
            loc['text'] = texts[loc.pop('text_ref')]
        data['markdown'] = markdown(p)
        self.check()
        checks = self.check('фрагменты',strict=True)
        self.assertFalse(checks['JSON'] or checks['Markdown'])
        checks = self.check('JSON / фрагменты',compact,strict=True)
        self.assertTrue(checks['Markdown'])

    def test_paraphrase_and_newlines(self):
        self.example('blind',True)
        self.trace['calls'][0]['request'].update(query='nonexistent_773',variants=['ОПЛАТА'])
        self.check(delivered=self.response['data']['markdown'].replace('\n','\r\n'))

    def test_blind_and_mutations(self):
        self.example('blind')
        self.check()
        self.check('coverage',strict=True)
        data = self.response['data']
        damaged = deepcopy(data['packet'])
        damaged['claims'][0]['limitations'] = []
        self.check('Markdown / ограничения',markdown(damaged))
        saved = data['packet']
        data['packet'] = damaged
        self.check('JSON / ограничения')
        data['packet'] = saved
        def forge_fragment(t,p):
            row = p['fragments'][0]
            old = row['id']
            row.update(text='Иное правило',id=digest('Иное правило'.encode()))
            for c in p['claims']:
                if c['definition']['text_ref']==old:
                    c['definition'].update(text_ref=row['id'],fragment_sha256=row['id'])

        self.mutate([
            ('текст фрагмента',forge_fragment),
            ('запись утверждения',lambda t,p:p['claims'][0].update(coverage={})),
            ('вопрос',lambda t,p:p.update(questions=[])),
            ('утверждения',lambda t,p:p.update(claims=[])),
            ('раздел',lambda t,p:p['evidence'][0].update(section='## Чужой')),
            ('хеш файла',lambda t,p:p['evidence'][0].update(sha256='0'*64)),
            ('хеш фрагмента',lambda t,p:p['evidence'][0].update(fragment_sha256='0'*64)),
            ('путь',lambda t,p:p['evidence'][0].update(path='../outside')),
            ('текст фрагмента',lambda t,p:p['fragments'][0].update(text='Иное правило')),
            ('ссылка',lambda t,p:p['claims'][0]['definition'].update(text_ref='absent')),
            ('ссылка',lambda t,p:p['claims'][0]['definition'].update(text='inline')),
            ('повтор',lambda t,p:p['fragments'].append(p['fragments'][0])),
            ('без ссылки',lambda t,p:p['fragments'].append(dict(id=digest(b'other'),text='other'))),
            ('полнота',lambda t,p:p.update(evidence=[])),
            ('S6',lambda t,p:p['claims'][0].update(agent_note='Владелец уже решил (S6)')),
            ('изоляция',lambda t,p:t['probes'].update(neighbor=True)),
            ('обращения',lambda t,p:t['calls'].pop(0)),
            ('архив',lambda t,p:t.update(archive_sha256='0'*64)),
            ('ID отправителя',lambda t,p:t.update(sender_ids=['new'])),
            ('прямое чтение',lambda t,p:t.update(direct_reads=['inputs/sources.md'])),
            ('код',lambda t,p:t['calls'][-1].update(exit=0)),
            ('поиск',lambda t,p:t['calls'][0]['response']['data'].update(candidates=[])),
            ('связь',lambda t,p:t['calls'][0]['response']['data']['candidates'][0].update(path=['bogus'])),
            ('журнал',lambda t,p:t.update(log='missing')),
        ])
        path = self.root/'inputs/sources.md'
        target = path.rename(self.lab/'outside')
        path.symlink_to(target)
        self.check('путь')


class ReferenceBoundaries(unittest.TestCase):
    """Independent examples for the reviewer, outside the seven-day input."""

    def test_moscow_creation_day(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        zone = ZoneInfo('Europe/Moscow')
        created = datetime.fromisoformat('2026-10-19T20:58:00+00:00').astimezone(zone)
        self.assertEqual(created.strftime('%H:%M'),'23:58')
        for utc,paid in [('20:57:59',False),('20:58:00',True),('20:59:59',True),
                         ('21:00:00',False),('21:02:00',False),(None,False)]:
            with self.subTest(utc=utc):
                event = (datetime.fromisoformat('2026-10-19T'+utc+'+00:00').astimezone(zone)
                         if utc else None)
                counted = event is not None and created<=event and event.date()==created.date()
                self.assertEqual((int(counted),1),(int(paid),1))

    def test_zero_denominators_in_source_expressions(self):
        import re
        import sqlite3
        from contextlib import closing
        s4,s5 = list(sections())[3:5]
        ratio = re.search(r'`(SUM\([^`]+)`',s4)[1]
        mean = re.search(r'(AVG\(.+\)) AS conversion',s5)[1]
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE days(paid_checkouts INTEGER, checkouts INTEGER)')
            query = f'SELECT {ratio}, {mean} FROM days'
            db.executemany('INSERT INTO days VALUES (?,?)',[(0,0),(0,0)])
            self.assertEqual(db.execute(query).fetchone(),(None,None))
            db.executemany('INSERT INTO days VALUES (?,?)',[(1,1),(0,3)])
            self.assertEqual(db.execute(query).fetchone(),(.25,.5))
