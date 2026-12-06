import unittest
from tests.test_cli import EX, Wire


class Review(Wire, unittest.TestCase):
    def test_navigation_inherits_sources_across_new_plan(self):
        self.approve(EX[2])
        item = dict(path='product/index.md',heading='Сводка',text='закрытая выдержка')
        batch = EX[4] | self.version() | dict(additions=[item],records=[],questions=[])
        self.call('validate',batch,2)
        item['purpose']='navigation'
        self.call('apply',batch)
        plan = EX[2]['plan'] | dict(read=['product/'])
        self.approve(EX[2] | dict(plan=plan,run_id='restricted'))
        self.access.update(read=['product/'],share=['product/'])
        self.assertNotIn('product/index.md',str(self.snapshot()))
        self.assertNotIn('product/index.md',str(self.call('inspect',EX[1])))

    def test_inspect_rechecks_source(self):
        self.blind()
        path = self.root/'inputs/sources.md'
        path.chmod(0o600)
        path.write_text(path.read_text().replace('На странице выбран web','Новый фильтр'))
        rows = {r['id']:r for r in self.snapshot()['records']}
        self.assertEqual(rows['c4']['freshness'],'stale')
        self.assertNotIn('text',rows['e4'])
        self.assertNotEqual(rows['c5']['freshness'],'stale')
