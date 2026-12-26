import tempfile
import unittest
from pathlib import Path
from openpyxl import Workbook
import core
import quality
from project import save, catalog
from field_registry import Registry


class Fields(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.data=self.root/'data'
        self.data.mkdir()
        (self.data/'book.csv').write_text('X11,X12\n100,50\n','utf8')
        (self.data/'book.txt').write_text('X11 [资产总计] - 元\nX12 [流动资产合计] - 元','utf8')
        self.reg=self.registry()

    def registry(self):
        save(self.root/'inputs.json',catalog(self.data))
        return Registry(self.root,dict(rounds=1),quality.registry(self.root))

    def test_exact_and_correction(self):
        with self.assertRaisesRegex(ValueError,'X11'):
            self.reg.verify('book.csv',[dict(code='X12',concept='总资产',reason='猜测')])
        self.assertFalse(self.reg.active)
        args=[dict(code='X11',concept='总资产')]
        self.reg.verify('book.csv',args)
        self.reg.verify('book.csv',args)
        self.assertEqual(len(self.reg.events),2)
        self.reg.before_code("df['X11']")
        with self.assertRaisesRegex(ValueError,'X12'):
            self.reg.before_code("df['X12']")
        self.reg.before_code("Path('a').write_text('X12')")

    def test_preferred_and_dynamic_output(self):
        with self.assertRaisesRegex(ValueError,'字段选择冲突'):
            self.reg.before_code("k=find(cols, path('book.txt'),'X12',['资产总计'])")
        save(self.root/'answer.json',dict(sources=[dict(file='book.csv',fields=['X11'])]))
        with self.assertRaisesRegex(ValueError,'verify_fields'):
            self.reg.check_output(self.root)

    def test_sheet_conflict_and_units(self):
        w=Workbook()
        w.active.append(['X11','X12'])
        w.active.append(['资产总计','非流动资产合计'])
        w.active.append(['万元','没有单位'])
        w.save(self.data/'book.xlsx')
        reg=self.registry()
        with self.assertRaisesRegex(ValueError,'单位冲突'):
            reg.verify('book.xlsx',[dict(code='X11',concept='资产总计',unit='元')])
        with self.assertRaisesRegex(ValueError,'表头冲突'):
            reg.verify('book.xlsx',[dict(code='X12',concept='流动资产合计')])

    def test_scope(self):
        for suffix in ['csv','txt']:
            (self.data/('other.'+suffix)).write_bytes((self.data/('book.'+suffix)).read_bytes())
        reg=self.registry()
        reg.verify('other.csv',[dict(code='X11',concept='资产总计')])
        with self.assertRaises(ValueError):
            reg.before_code("read('book.csv')['X11']")
        (self.data/'book.txt').write_text('X11 [changed] - note','utf8')
        with self.assertRaisesRegex(ValueError,'版本'):
            reg.verify('book.csv',[dict(code='X11',concept='资产总计')])

    def test_tools_and_free_code(self):
        (self.root/'TASK.md').write_text('总资产','utf8')
        save(self.root/'task.json',{'submission':{}})
        calc=dict(tool='construct_variable',args=dict(source='raw',name='new',variable='result',
                formula='X11 + X11',zero='na',missing='na'))
        code="""import csv,json
from pathlib import Path
v=float(next(csv.DictReader(open('data/book.csv')))['X11'])
Path('output/answer.json').write_text(json.dumps({'amount':v}))
Path('output/evidence.md').write_text('book.csv X11')
"""
        seen=[]
        actions=iter([dict(action='execute_plan',steps=[
            dict(tool='load_dataset',args=dict(file='book.csv',name='raw')),calc]),
            dict(action='run_code',code=code),
            dict(action='call_tool',tool='verify_fields',args=dict(file='book.csv',
                bindings=[dict(code='X11',concept='资产总计')])),
            dict(action='call_tool',**calc),
            dict(action='run_code',code=code),dict(action='finish')])
        def agent(ctx,left):
            seen.append(str(ctx['recent']))
            return next(actions)
        p=core.start(self.root,self.root/'runs',agent)
        self.assertIn('verify_fields',seen[1])
        self.assertIn('verify_fields',seen[2])
        self.assertIn('PASS',seen[4])
        self.assertEqual(core.read(p/'state.json')['status'],'checked')
        self.assertEqual(len(core.read(p/'research.json')['field_registry']),1)
