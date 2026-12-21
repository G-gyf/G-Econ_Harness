import unittest,tempfile
from core import *
from h1 import DEMO

class Controller(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.src=self.base/'src'
        (self.src/'data').mkdir(parents=True)
        (self.src/'data/sample.csv').write_text('x\n2\n4\n6\n','utf8')
        (self.src/'TASK.md').write_text('mean')
        save(self.src/'task.json',{'submission':{}})
    def test_dependencies(self):
        batch=dict(action='execute_plan',steps=[
            dict(id='a',tool='verify_rows',args=dict(file='sample.csv',expected=4)),
            dict(id='b',tool='inventory',depends_on=['a']),
            dict(id='c',tool='inventory',depends_on=[])])
        p=start(self.src,self.base,scripted([batch,dict(action='report_blocker')]))
        self.assertEqual([x[1]['level'] for x in read(p/'state.json')['recent']],['WARN','SKIP','PASS'])
    def test_approval(self):
        for mode in ('M1','M2'):
            a=scripted([dict(action='update_plan',major=mode=='M1',plan=['mean']),
                dict(action='run_code',code=DEMO),dict(action='finish')])
            p=start(self.src,self.base,a,mode)
            self.assertEqual(read(p/'state.json')['status'],'paused')
            drive(p,a,True)
            self.assertEqual(read(p/'state.json')['status'],'checked')
    def test_retry(self):
        p=start(self.src,self.base,scripted([dict(action='run_code',code='raise KeyError()'),
            dict(action='run_code',code=DEMO),dict(action='finish')]))
        self.assertEqual(check(p/'output')['mean'],4)
        self.assertEqual(sum(read(p/'state.json')['failures'].values()),1)
    def test_timeout(self):
        p=start(self.src,self.base,scripted([]),seconds=0)
        self.assertEqual(read(p/'state.json')['status'],'timeout')
    def test_replay(self):
        p=demo(self.base)
        self.assertEqual(read(p/'state.json')['status'],'checked')
        self.assertEqual(check(p/'replay-4/output'),{'mean':4})
