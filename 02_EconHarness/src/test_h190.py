import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import core, judgment, bench_worker
from h1 import DEMO
from stat_ops import _statistics

RUN=dict(action='run_code',code=DEMO)
END=dict(action='finish')
DOUBT=dict(action='report_blocker',reason='无法断定最佳口径')
OPTION=dict(action='run_code',code=DEMO.replace('sum(values)','2*sum(values)')+'\nprint(8)',
            sensitivity=dict(alternatives=['A','B'],impact='样本差异大',diagnostic='需实际复算'))

class Decisions(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.src=self.base/'src'
        (self.src/'data').mkdir(parents=True)
        (self.src/'data/sample.csv').write_text('x\n2\n4\n6\n')
        (self.src/'TASK.md').write_text('标准化 sample.csv\n## 八模块统一交付协议\n缩尾','utf8')
        core.save(self.src/'task.json',dict(submission={}))

    def play(self,*actions,review=False,seconds=1200):
        agent=core.scripted(actions)
        agent.independent_review=review
        self.root=core.start(self.src,self.base,agent,benchmark=True,seconds=seconds)
        return core.read(self.root/'state.json')

    def test_redirect(self):
        state=self.play(DOUBT,dict(action='request_approval'),RUN,DOUBT)
        self.assertEqual(state['status'],'checked')
        self.assertEqual(state['judgment']['recommended'],['standardize'])
        self.assertEqual(state['judgment']['redirects'],3)

    def test_missing(self):
        (self.src/'TASK.md').write_text('必须读取 y.csv')
        missing=dict(DOUBT,missing_file='y.csv',alternatives_checked='仅有 x 无法计算 y')
        state=self.play(dict(missing,missing_file='sample.csv'),dict(missing,missing_file='z.csv'),missing)
        self.assertEqual(state['status'],'blocked')
        self.assertEqual(state['rounds'],3)
        self.assertEqual(state['judgment']['missing']['file'],'y.csv')

    def test_isolation(self):
        with patch.object(core,'execute',bench_worker.execute):
            state=self.play(OPTION,RUN,OPTION,OPTION)
        self.assertEqual(state['status'],'checked')
        self.assertEqual(state['candidate_rounds'],[2])
        self.assertEqual(core.read(self.root/'output/answer.json')['mean'],4)
        self.assertEqual(state['judgment']['sensitivity']['result']['summary'].strip(),'8')
        self.assertGreater(state['judgment']['spent_s'],0)

    def test_optional_error(self):
        state=self.play(RUN,dict(OPTION,code='raise ValueError()'),END)
        self.assertEqual(state['status'],'checked')
        self.assertIn('error',state['judgment']['sensitivity']['result'])

    def test_insufficient(self):
        state=self.play(RUN,dict(OPTION,sensitivity={}),END)
        self.assertEqual(state['status'],'checked')
        self.assertNotIn('sensitivity',state['judgment'])

    def test_limits(self):
        state={'judgment':{'spent_s':0}}
        for spent,left,expect in [(0,2400,360),(340,1500,20),(0,500,20),(0,479,0),(361,2000,0)]:
            state['judgment']['spent_s']=spent
            self.assertEqual(judgment.available(state,2400,lambda:left),expect)

    def test_ambiguous_terms(self):
        for phrase in ('Bartlett 核滞后 3 期 HAC','不加滞后','年末合并报表','倾向得分匹配','标准化差异'):
            self.assertEqual(judgment.routes(phrase,core.TOOLS),[])

    def test_delivery_reserve(self):
        with patch('independent_review.check') as reviewer:
            state=self.play(DOUBT,DOUBT,RUN,OPTION,END,review=True)
            reviewer.assert_not_called()
        self.assertEqual(state['status'],'checked')
        self.assertNotIn('sensitivity',state['judgment'])

    def test_review(self):
        def check(agent,root,state,fixed,notes,left,log):
            self.assertTrue(0<left()<=360-state['judgment']['spent_s'])
            state['independent_review']=dict(verdict='uncertain')
            return True
        with patch('independent_review.check',side_effect=check) as reviewer:
            state=self.play(RUN,OPTION,END,END,review=True,seconds=2400)
            reviewer.assert_called_once()
        self.assertEqual(state['status'],'checked')

    def test_standardize(self):
        data=pd.DataFrame(dict(g=[1,1,1,2,2,3],x=[2,4,None,3,3,5]))
        out,stats=_statistics(data,'standardize',['x'],['g'],dict(ddof=0))
        self.assertEqual(out.x[:2].tolist(),[-1,1])
        self.assertTrue(out.x[2:].isna().all())
        self.assertEqual(stats['boundaries'][1]['undefined'],2)
        with self.assertRaises(ValueError):
            _statistics(data,'standardize',['x'],[],dict(ddof=2))

    def test_portable_tool(self):
        batch=dict(action='execute_plan',steps=[
            dict(tool='load_dataset',args=dict(file='sample.csv',name='raw')),
            dict(tool='standardize',args=dict(source='raw',name='z',columns=['x'],by=[],ddof=1))])
        code=DEMO.replace('sum(values)/len(values)',"float(tables['z'].x.iloc[0])")
        with patch.object(core,'execute',bench_worker.execute):
            state=self.play(batch,dict(RUN,code=code,datasets=['z']),END)
            self.assertEqual(state['status'],'checked')
            portable=(self.root/'output/analysis.py').read_text('utf8')
            bench_worker.execute(self.src,portable,30)
            self.assertEqual(core.read(self.src/'output/answer.json')['mean'],-1)
