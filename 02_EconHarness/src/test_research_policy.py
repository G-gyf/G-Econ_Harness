import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd

import delivery
import pipeline
import research_policy as policy
import task_contract as contract
from project import save


class Acceptance(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)
        (self.p/'evidence.md').write_text('checked')
        (self.p/'analysis.py').write_text('pass')
        (self.p/'detail.csv').write_text('id,x\n001,1\n')
        self.rules=contract.compile_public('detail.csv，列为 id, x。模型代码 ols。results[0] 字段为 beta, n。samples[0].n 为明细行数。')
        self.answer=dict(models=[dict(estimator='ols')],samples=[dict(n=1)],results=[dict(beta=0,n=1)])

    def check(self):
        save(self.p/'answer.json',self.answer)
        return delivery.inspect(self.p,dict(public_checks=self.rules))

    def test_named(self):
        self.check()
        self.answer['results']=[[0,1]]
        with self.assertRaisesRegex(ValueError,'具名'):
            self.check()
        self.answer['results']=[dict(beta=0)]
        with self.assertRaisesRegex(ValueError,'缺字段'):
            self.check()

    def test_rows(self):
        self.answer['samples'][0]['n']=2
        with self.assertRaisesRegex(ValueError,'实际'):
            self.check()
        (self.p/'detail.csv').write_text('x,id\n1,001\n')
        with self.assertRaisesRegex(ValueError,'列名'):
            self.check()

    def test_nested_schema(self):
        spec=dict(type='array',minItems=1,items=dict(type='object',required=['n'],
                  properties=dict(n=dict(type='integer'))))
        self.assertTrue(delivery._matches([{'n':0}],spec))
        for value in [[],[{}],[{'n':True}],[[2]]]:
            self.assertFalse(delivery._matches(value,spec))

    def test_advice(self):
        rules=policy.match('连续变量描述统计')
        self.assertEqual(len(policy.review(rules,{},'按研究要求保留原值')),0)
        self.assertTrue(policy.review(rules,{},''))
        summary=dict(a=dict(count=3),b=dict(count=2))
        self.assertTrue(policy.review(rules,dict(results=[dict(summary=summary)]),'保留原值'))

    def test_annual_identity(self):
        table=pd.DataFrame(dict(stock=['01','01','02','02','03','04','08','08'],
            firm=['a','a','b','c','d','d','e','f'],
            yr=['2019-12-31','2020','2019','2020','2019','2020','2020','2020'],
            listed=['2020-05-01']*8))
        with patch.object(pipeline,'fetch',return_value=table):
            r=policy.audit_identity(self.p,'df','stock','firm','yr',listed='listed',start=2020)
        self.assertEqual(r['same_entity_pairs'],1)
        for name,n in dict(duplicate_key_rows=2,not_yet_listed=0,identity_change=1,
                           possible_code_change=1,unavailable_history=1).items():
            self.assertEqual(r['counts'][name],n)

    def test_common_members(self):
        df=pd.DataFrame(dict(k=['01','02','03'],x=[1,2,None],y=[None,2,3]))
        with patch.object(pipeline,'fetch',side_effect=[df,df.iloc[[0]]]):
            r=policy.audit_common_sample(self.p,'source',['k'],['x','y'],'reference')
        self.assertEqual(r['common']['rows'],1)
        self.assertEqual(r['comparison']['added'],1)
        self.assertEqual(r['level'],'WARN')

    def test_reference(self):
        table=pd.DataFrame(dict(stock=['a','a','b'],firm=['1','1','2'],yr=[2019,2020,2020]))
        ref=pd.DataFrame(dict(code=['a','b','c'],year=[2020]*3))
        with patch.object(pipeline,'fetch',side_effect=[table,ref]):
            r=policy.audit_identity(self.p,'id','stock','firm','yr',reference='data',
                                    reference_keys=['code','year'])
        self.assertEqual(r['same_entity_pairs'],1)
        self.assertEqual(r['counts']['unverified_current'],1)
        self.assertEqual(r['counts']['unavailable_history'],1)

    def test_bounds(self):
        df=pd.DataFrame(dict(k=list('abcde'),year=[1,1,2,2,2],x=[1,5,10,50,None]))
        processed=df.assign(x=[2,4,20,40,None]).iloc[::-1]
        for group,level in [(['year'],'PASS'),([], 'FAIL')]:
            with patch.object(pipeline,'fetch',side_effect=[df,processed]):
                result=policy.audit_winsor(self.p,'a','b',['k'],['x'],group,.25,.75)
            self.assertEqual(result['level'],level)
