"""Synthetic checks for field identity and controller recovery."""
import json
import tempfile
import unittest
from pathlib import Path
from openpyxl import Workbook
import core,field_registry,quality,bench_worker,model
from project import catalog,save

class Recovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)
        data=self.p/'data'
        data.mkdir()
        w=Workbook()
        w.active.title='first'
        w.create_sheet('0')
        for ws in w:
            ws.append(['X01','X02'])
            ws.append(['利润','收入'])
        w.save(data/'a.xlsx')
        (data/'a.txt').write_text('X01 [利润] - 元\nX02 [收入] - 元','utf8')
        save(self.p/'inputs.json',catalog(data))
        self.state=dict(rounds=1)
        self.notes=quality.registry(self.p)
        self.reg=field_registry.Registry(self.p,self.state,self.notes)
        self.item=[dict(code='X01',concept='利润')]
        (self.p/'TASK.md').write_text('计算利润','utf8')
        save(self.p/'task.json',dict(submission={}))

    def test_same_sheet(self):
        r=self.reg
        for s in ('first',0):
            r.verify('data/a.xlsx',self.item,s)
        self.assertEqual(len(r.events),1)
        r.before_tool('compute',dict(file='a.xlsx',sheet=0,column='X01'))
        r.before_code("pd.read_excel('data/a.xlsx')['X01']")
        save(self.p/'answer.json',dict(sources=[dict(file='a.xlsx',sheet='first',fields=['X01'])]))
        r.check_output(self.p)
        with self.assertRaisesRegex(ValueError,'X02') as cm:
            r.before_code("df[['X01','X02']]")
        self.assertNotIn('X01',str(cm.exception))

    def test_cross_sheet(self):
        r=self.reg
        r.verify('a.xlsx',self.item,0)
        for x in (1,'0'):
            with self.assertRaisesRegex(ValueError,'verify_fields'):
                r.before_code(f"pd.read_excel('a.xlsx',sheet_name={x!r})['X01']")
            with self.assertRaises(ValueError):
                r.before_tool('compute',dict(file='a.xlsx',sheet=x,column='X01'))
            save(self.p/'answer.json',dict(sources=[dict(file='a.xlsx',sheet=x,fields=['X01'])]))
            with self.assertRaises(ValueError):r.check_output(self.p)
        r.verify('a.xlsx',self.item,'0')
        r.before_code("pd.read_excel('data/a.xlsx',1)['X01']")
        self.assertEqual(len(r.active),2)
        for v in [True,-1,2,'missing']:
            with self.assertRaises(ValueError):r.verify('a.xlsx',self.item,v)
        with self.assertRaises(ValueError):r.before_code("pd.read_excel('a.xlsx',sheet_name=idx)['X01']")

    def test_resume_changed_source(self):
        self.reg.verify('a.xlsx',self.item,0)
        row=next(iter(self.reg.active.values()))
        self.state['field_registry']={'old':dict(row,sheet='first')}
        reg=field_registry.Registry(self.p,self.state,self.notes)
        reg.before_code("df['X01']")
        (self.p/'data/a.xlsx').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'来源已变化'):reg.before_code("df['X01']")

    def test_root_cause(self):
        actions=[dict(action='run_code',code=f"df['X01'] # {i}") for i in range(3)]
        actions.insert(1,dict(action='call_tool',tool='inventory'))
        path=core.start(self.p,self.p/'runs',core.scripted(actions))
        s=core.read(path/'state.json')
        self.assertEqual(s['status'],'stalled')
        self.assertEqual(s['rounds'],4)
        self.assertEqual(list(s['failures'].values()),[3])
        self.assertIn('X01',str(s['unresolved_cause']))

    def test_repair_is_local(self):
        contexts=[]
        def agent(ctx,left):
            contexts.append(ctx)
            if len(contexts)==1:return dict(action='call_tool',tool='inventory')
            if len(contexts)==2:raise model.ProtocolError('one action',5)
            return dict(action='report_blocker')
        path=core.start(self.p,self.p/'runs',agent)
        self.assertEqual(contexts[-1]['repair_action']['position'],5)
        history=core.read(path/'state.json')['history']
        self.assertIn('a.xlsx',str(history[0]['result']))
        self.assertEqual(len(history),2)

    def test_cli(self):
        path=self.p/'trial-1'
        path.mkdir()
        code="""import argparse
p=argparse.ArgumentParser()
p.add_argument('--data',required=True)
p.add_argument('--out',required=True)
args=p.parse_args()
print(args.data,args.out)"""
        self.assertEqual(bench_worker.execute(path,code,30)['summary'].strip(),'data output')
