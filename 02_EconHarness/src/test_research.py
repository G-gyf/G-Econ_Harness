import tempfile,unittest
from core import *
from h1 import DEMO

def change(formula):
    return [dict(kind='variable',name='X',definition=formula,reason='synthetic test')]

def trial(code):
    return dict(action='run_code',code=DEMO+"\nPath('output/table.csv').write_text("+repr(code)+")")

class Research(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.src=self.base/'task'
        (self.src/'data').mkdir(parents=True)
        (self.src/'data/sample.csv').write_text('x\n2\n4\n6\n','utf8')
        (self.src/'TASK.md').write_text('mean')
        save(self.src/'task.json',{'submission':{}})
        self.actions=[dict(action='call_tool',tool='profile',args={'file':'sample.csv'}),
            dict(trial('x\n2\n4\n6'),research=change('x')),
            dict(action='update_plan',plan=['revise'],research=change('x/2')),
            dict(action='finish')]
    def test_approve(self):
        agent=scripted(self.actions+[trial('x\n1\n2'),dict(action='finish')])
        p=start(self.src,self.base,agent,'M1')
        self.assertEqual(read(p/'state.json')['status'],'paused')
        drive(p,agent,True)
        s=read(p/'state.json')
        self.assertEqual(s['status'],'checked')
        self.assertEqual(sum(s['failures'].values()),1)
        rec=read(p/'research.json')
        self.assertEqual(rec['observed_tables'][0]['rows'],3)
        self.assertEqual(rec['lineage'][-1]['changes_vs_previous_output'],{'table.csv':-1})
        self.assertTrue(rec['revisions'][1]['approved'])
        self.assertEqual(rec['lineage'][-1]['definitions']['variable/X'],2)
    def test_reject(self):
        agent=scripted(self.actions)
        p=start(self.src,self.base,agent,'M1')
        drive(p,agent,False)
        s=read(p/'state.json')
        self.assertEqual(s['status'],'checked')
        self.assertEqual(s['research']['variable/X']['definition'],'x')
        self.assertFalse(s['approvals'][0]['approved'])
    def test_failed_code(self):
        agent=scripted([dict(action='run_code',code='raise ValueError()',research=change('bad')),
                        dict(action='report_blocker')])
        p=start(self.src,self.base,agent)
        self.assertFalse(read(p/'research.json')['current'])

