"""Offline scientific decision checks. No model requests."""
import tempfile, unittest
from pathlib import Path
import auto_audit, core, decision_review as dr, research, research_policy
from h1 import DEMO

TASK='企业上一年资产负债率，比较共同样本，核对连续变量极值。'
CHOICE=dict(kind='decision',name='time',definition='同企业按年配对',reason='年度口径',
            quote='上一年',impact='断档保留缺失',alternative='按上一行',tradeoff='可能跨年')
ANSWER=dict(operations=[dict(type='outliers',method='raw')])

class Decisions(unittest.TestCase):
    def setUp(self):
        self.s=dict(rounds=1,judgment={},lineage=[{}])
    def assess(self,**kw):
        item=dict(CHOICE,**kw)
        entry=research.changes(self.s,dict(action='run_code',research=[item]))['decision/time']
        return dr.assess(entry,self.s,TASK,ANSWER)
    def test_task(self):
        self.assertEqual(self.assess()['references'][0]['source'],'task')
        self.assertTrue(self.assess(quote='指定缩尾')['notes'])
    def test_provenance(self):
        for source,valid in [('tool',True),('controller',True),('submitted',False),('model',False)]:
            auto_audit.remember(self.s,source,{'rows':10},source)
            self.assertEqual(not self.assess(fact=source,fact_revision=1)['notes'],valid)
        self.assertTrue(self.assess(fact='tool',fact_revision=True)['notes'])
        self.assertTrue(self.assess(fact=[],fact_revision=1)['notes'])
    def test_reopen(self):
        auto_audit.remember(self.s,'table/file',{'rows':10},'controller')
        self.s['lineage'][-1]['memory_versions']={'table/file':1}
        self.assertFalse(self.assess(fact='table/file',fact_revision=1)['notes'])
        auto_audit.remember(self.s,'table/file',{'rows':12},'controller')
        for rev in (1,2):
            self.assertTrue(self.assess(fact='table/file',fact_revision=rev)['notes'])
    def test_revision(self):
        def apply(**data):
            action=dict(action='update_plan',research=[dict(CHOICE,**data)])
            research.apply(self.s,research.changes(self.s,action),False)
        apply()
        apply()
        apply(impact='减少配对')
        self.assertEqual(len(self.s['revisions']),2)
        self.assertEqual(self.s['revisions'][0]['basis']['impact'],CHOICE['impact'])
    def test_comparison(self):
        for bad in [dict(alternative=CHOICE['definition']),dict(tradeoff=''),dict(impact=' ')]:
            self.assertTrue(self.assess(**bad)['notes'])
        self.assertFalse(self.assess()['notes'])
    def test_binding(self):
        target='operations.0.method'
        self.assertFalse(self.assess(target=target,selected='raw')['notes'])
        self.assertTrue(self.assess(target=target,selected='linear01')['notes'])
        for p in ['operations.-1.method','operations.4','operations','',{},'a'*200]:
            self.assertTrue(self.assess(target=p,selected='raw')['notes'])
    def test_hac(self):
        for task in ['简单平均','HAC 滞后 3 期','均值\n## 统一交付协议\n同比']:
            self.assertFalse(dr.questions(task,research_policy.match(task),self.s))
    def test_dynamic(self):
        auto_audit.record(self.s,'identity',dict(level='WARN'))
        self.assertIn('identity',dr.questions('',{},self.s))
        self.assertIn('sample',dr.questions(TASK,{},self.s))
    def test_code(self):
        self.assertEqual(dr.positional_lines("# x.shift()\nx.groupby('id').shift(1)"),[2])
        self.assertFalse(dr.positional_lines("x.shift(1,freq='YS')"))
        self.assertFalse(dr.review(self.s,'',{},'x.diff()',{}))
        self.assertTrue(dr.review(self.s,TASK,{},'x.diff()',{'time':'check'}))
    def test_guard(self):
        code="""d['prev']=d.groupby('firm')['year'].shift(1)
d['lag']=d.groupby('firm')['x'].shift(1)
ok=d['year']-d['prev']==1
d['value']=np.where(ok,d['lag'],np.nan)"""
        self.assertFalse(dr.positional_lines(code))
        for changed in (code.replace('==1','==2'),code.replace('where(ok','where(~ok'),
                        code.split("d['value']")[0],code.replace("groupby('firm')['x']","groupby('industry')['x']")):
            self.assertIn(2,dr.positional_lines(changed))

    def test_old_decision(self):
        self.s['research']={'decision/key':dict(definition='A',revision=1)}
        self.assertFalse(dr.review(self.s,TASK,ANSWER,'',{}))
        review=self.s['lineage'][-1]['decision_review']
        self.assertIn('tails',review['unlinked'])
        self.assertIn('decision/key',review['records'])

    def test_repeat(self):
        def next_review(code):
            self.s['lineage'].append({})
            return dr.review(self.s,TASK,{},code,{'time':'check'})
        self.assertTrue(next_review('x.shift()'))
        self.assertFalse(next_review('x.shift()'))
        self.assertTrue(self.s['lineage'][-1]['decision_review']['alerts'])
        self.assertFalse(next_review('x.mean()'))
        self.assertTrue(next_review('x.shift()'))

    def test_integration(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            src=base/'src'
            (src/'data').mkdir(parents=True)
            (src/'data/sample.csv').write_text('x\n2\n4\n6\n')
            (src/'TASK.md').write_text(TASK,'utf8')
            core.save(src/'task.json',dict(submission={}))
            contexts=[]
            def agent(ctx,remaining):
                contexts.append(ctx)
                if len(contexts)==1:
                    return dict(action='run_code',code=DEMO,research=[dict(CHOICE,quote='不存在的引文')])
                return dict(action='finish',reason='题面只指定上一年')
            root=core.start(src,base,agent,benchmark=True)
            s=core.read(root/'state.json')
            self.assertEqual(s['status'],'checked')
            self.assertEqual(s['rounds'],2)
            self.assertIn('time',contexts[0]['decision_guide']['questions'])
            self.assertNotIn('decision_guide',contexts[1])
            self.assertIn('decision_review',contexts[1]['completion_review'])
            self.assertIn('decision_review',core.read(root/'candidate-1.json')['review'])
            audit=core.read(root/'research.json')['lineage'][-1]['decision_review']
            self.assertEqual(audit['response'],'题面只指定上一年')
            self.assertEqual(audit['records']['decision/time']['notes'],['题面引文未匹配'])
