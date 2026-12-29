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


    def test_plan_declarations(self):
        for tool in ('inventory','unknown'):
            action=dict(action='execute_plan',steps=[dict(tool=tool,args={})],research=change('x'))
            p=start(self.src,self.base,scripted([action,dict(action='report_blocker')]))
            self.assertEqual('variable/X' in read(p/'state.json')['research'],tool=='inventory')

    def test_annual_membership(self):
        root=self.src
        name='上市公司基本信息.csv'
        ref=root/'data'/name
        ref.write_text('股票代码,上市公司ID,统计截止日期,首次上市日期\n001,99,2012-12-31,2013-01-01\n001,99,2013-12-31,2013-01-01\n','utf8')
        save(root/'inputs.json',{name:digest(ref)})
        (root/'output').mkdir()
        out=root/'output/evidence.csv'
        out.write_text('year,firm_id\n2012,001\n2013,001\n','utf8')
        def check(task):
            return auto_audit.final_membership(root,dict(rounds=1),task,lambda:30)[0]['result']
        self.assertEqual(check('2012至2013各年末均上市')['rows'],2)
        self.assertEqual(check('2012至2013各年末均上市')['level'],'FAIL')
        self.assertEqual(check('身份有效，上一自然年差分')['level'],'WARN')
        out.write_text('year,firm_id\n2013,001\n','utf8')
        self.assertEqual(check('身份有效，上一自然年差分')['level'],'PASS')
        self.assertEqual(auto_audit.final_membership(root,dict(rounds=1),'一般描述统计',lambda:30),[])
