import unittest,tempfile
from core import *
from project import init
from test_research import trial,change

class Scopes(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.src=self.base/'src'
        self.project=self.base/'project'
        init(self.project)
        (self.src/'data').mkdir(parents=True)
        (self.src/'data/sample.csv').write_text('x\n2\n4\n6\n','utf8')
        (self.src/'TASK.md').write_text('mean')
        save(self.src/'task.json',{'submission':{}})
    def submit(self,scheme,formula,contract=None):
        a=dict(trial('x\n2\n4\n6'),research=change(formula))
        return start(self.src,self.base,scripted([a,dict(action='finish')]),
                     project=self.project,scheme=scheme,contract=contract)
    def test_override(self):
        self.submit('@project','x')
        p=self.submit('main','x',dict(dependencies={'answer.json':['variable/X'],'table.csv':[]}))
        self.submit('main','log(x)')
        self.assertEqual(schemes.load(self.project,'main')[1]['variable/X']['definition'],'log(x)')
        self.assertEqual(schemes.load(self.project,'robust')[1]['variable/X']['definition'],'x')
        with schemes.transaction(self.project) as (_,v,data):
            self.assertEqual(v,3)
            files=data['outputs'][p.name]['files']
            self.assertEqual(files['answer.json']['status'],'stale')
            self.assertEqual(files['table.csv']['status'],'unchanged')
            self.assertEqual(files['evidence.md']['status'],'review')
        isolated=start(self.src,self.base,scripted([dict(action='report_blocker')]))
        self.assertEqual(read(isolated/'state.json')['research'],{})
    def test_member_gate(self):
        rule=dict(input='sample.csv',output='table.csv',keys=['x'],policy='fixed')
        actions=[trial('x\n2\n4\n8'),dict(action='finish'),trial('x\n4\n6\n2'),dict(action='finish')]
        p=start(self.src,self.base,scripted(actions),contract=dict(samples=[rule]))
        r=read(p/'research.json')['member_checks']
        self.assertEqual([(x['result']['level'],x['result']['added'],x['result']['removed']) for x in r],
                        [('FAIL',1,1),('PASS',0,0)])
        self.assertEqual(read(p/'state.json')['status'],'checked')
    def test_duplicates(self):
        (self.src/'data/b.csv').write_text('x,y\n2,a\n2,b\n,c\n','utf8')
        d=samples.check_keys(self.src,'b.csv',['x'])
        self.assertEqual((d['duplicate_excess'],d['missing_keys']),(1,1))
        self.assertEqual(samples.compare_samples(self.src,'sample.csv','b.csv',['x'],'subset')['level'],'FAIL')
    def test_required(self):
        actions=[trial('x\n2'),dict(action='finish'),dict(action='report_blocker')]
        p=start(self.src,self.base,scripted(actions),project=self.project,scheme='main',contract={'required':['variable/X']})
        self.assertEqual(read(p/'state.json')['status'],'blocked')
        self.assertEqual(schemes.load(self.project,'main')[0],0)
    def test_audit(self):
        (self.src/'data/b.csv').write_text('x\n2\n2\n4\n','utf8')
        args=(self.src,'sample.csv','b.csv',['x'],'left')
        self.assertEqual(samples.merge_audit(*args,'m:1')['level'],'FAIL')
        self.assertEqual(samples.merge_audit(*args,'1:m')['projected_rows'],4)
        self.assertEqual(samples.describe(self.src,'sample.csv','x',1)['sd'],2)
        self.assertAlmostEqual(samples.describe(self.src,'sample.csv','x',0)['sd'],(8/3)**.5)
