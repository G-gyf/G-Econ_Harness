import unittest,tempfile,json
from pathlib import Path
import pandas as pd
import core,model,study_flow as flow
from h1 import DEMO

class Study(unittest.TestCase):
    def setUp(self):
        self.df=pd.DataFrame(dict(firm=['01','01','02'],year=[2019,2021,2020],x=[1,2,300]))
        self.keys=['firm','year']
        self.s=dict(rounds=3,lineage=[{}])
    def test_order(self):
        with self.assertRaises(ValueError):flow.sample_flow(dict(final=self.df,history=self.df),self.keys)
        with self.assertRaises(ValueError):flow.sample_flow(dict(history=self.df,final=self.df),['firm'])
    def test_members(self):
        r=flow.sample_flow(dict(history=self.df,candidate=self.df.iloc[:2],final=self.df.iloc[:1],
            estimated=self.df.iloc[1:2]),self.keys,dict(candidate='筛选行业',final='完整案例'),year='year')
        self.assertEqual(r['review'],['estimated'])
        self.assertEqual(r['stages']['history']['gaps'],1)
        self.assertEqual(r['stages']['estimated']['added'],1)
    def test_diagnose(self):
        self.assertNotIn('comparison',flow.diagnose(self.df,['x'])['diagnosis']['x'])
        r=flow.diagnose(self.df,['x'],[0,.5])['diagnosis']['x']['comparison']
        self.assertEqual((r['changed'],r['rows'],self.df.x.max()),(1,3,300))
    def test_high(self):
        b={}
        flow.track(self.s,[dict(check='final_membership',result=dict(level='WARN',rows=1))],b)
        with self.assertRaises(ValueError):flow.respond(self.s,dict(reason='已知悉'))
        flow.respond(self.s,dict(responses={'3-1':dict(evidence='原始名录历史代码映射',reason='已查到期初企业代码未变')}))
        self.assertEqual(b['must_address'][0]['status'],'explained')
    def test_malformed(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            (root/'output').mkdir()
            (root/'output/sample_stages.json').write_text('{"stages":{"final":"../x.csv"}}')
            checks=[]
            flow.inspect_stages(root,self.s,checks)
            self.assertEqual(checks[0]['result']['level'],'WARN')
    def test_recheck(self):
        flow.track(self.s,[dict(check='final_membership',result=dict(level='WARN',rows=1))],{})
        for n,checks in [(4,[]),(5,[dict(check='final_membership',result=dict(level='PASS'))])]:
            self.s['rounds']=n
            self.s['lineage'].append({})
            flow.track(self.s,checks,{})
        self.assertEqual(self.s['lineage'][0]['issues'][0]['status'],'carried')
        self.assertEqual(self.s['lineage'][1]['issues'][0]['status'],'rechecked')
        self.assertFalse(self.s['lineage'][2]['issues'])
    def test_identity_and_native_flow(self):
        flow.register(self.s,dict(tool='audit_stages',args=dict(keys=self.keys)),dict(
            stages={},level='WARN',review=['final']))
        brief={}
        flow.track(self.s,[dict(check='identity',result=dict(level='WARN',counts={'unavailable_history':1}))],brief)
        self.assertEqual([x['check'] for x in brief['must_address']],['identity','audit_stages'])
        with self.assertRaises(ValueError):flow.respond(self.s,{})
    def test_recipe(self):
        self.s['tool_sequence']=['headers','profile','panel_change']
        self.assertEqual(flow.recipe(self.s,'a',['headers','profile'],'candidate')['recipe']['status'],'validated')
        self.assertEqual(flow.recipe(self.s,'b',['panel_change'],'candidate')['recipe']['risk'],'high')
        with self.assertRaises(ValueError):flow.recipe(self.s,'c',['x'],'candidate')
    def test_protocol(self):
        a=model.parse_action('{"action":"execute_plan","steps":{"tool":"inventory"}}')
        self.assertEqual(a['steps'],[{'tool':'inventory'}])
    def test_offsets(self):
        from auto_audit import annual_offsets
        self.assertEqual(annual_offsets(dict(variables=[dict(lag='t'),dict(lag='t - 1'),
            dict(lag='t-2',definition='revenue_growth_lag2')])),({1,2,3},False))
        self.assertEqual(annual_offsets(dict(variables=[dict(lag='t+2')])),(set(),True))
    def test_partial_history(self):
        from auto_audit import annual_scopes
        scopes=annual_scopes(dict(variables=[dict(name='x',lag=1),dict(name='v',lag='t-1',
            definition='同比增长率，连续三个自然年')]),self.df.assign(v=[None,1,2]))
        self.assertEqual({k:len(x) for k,x in scopes.items()},{0:3,1:3,2:2,3:2,4:2})
    def test_real_controller(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t)
            src=base/'src'
            (src/'data').mkdir(parents=True)
            (src/'data/sample.csv').write_text('x\n2\n4\n6\n')
            (src/'TASK.md').write_text('mean')
            core.save(src/'task.json',{'submission':{}})
            actions=iter([dict(action='call_tool',tool='diagnose_values',args=dict(file='sample.csv',columns=['x'])),
                dict(action='run_code',code=DEMO,major=True,research=[dict(kind='decision',name='tails',definition='原值',reason='原始范围')]),
                dict(action='finish'),dict(action='finish',responses={'2-1':dict(evidence='样本范围二至六，无异常',reason='缩尾将改变已核实的记录，故保留')})])
            root=core.start(src,base,core.scripted(actions),research_checks=True)
            state=core.read(root/'state.json')
            self.assertEqual(state['status'],'checked')
            self.assertEqual(state['rounds'],4)
            self.assertEqual(state['diagnostics'][0]['level'],'PASS')
            self.assertEqual(state['lineage'][-1]['issues'][0]['status'],'explained')
