"""Offline tests. No model or submission execution."""
import unittest,tempfile,shutil
import modules_runner as m, judge294 as j, course8_resume as c
import pandas as pd

class Recovery(unittest.TestCase):
    def attempt(self,batch,k,change):
        source=m.RESULTS/'EconHarness'/batch/k
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'output'
            shutil.copytree(source/'output',p)
            a=m.read(p/'answer.json')
            change(p,a)
            m.put(p/'answer.json',a)
            old=m.files(p)
            r=m.regrade_saved(k,p,m.read(source/'run.json'),engine=j)
            self.assertEqual(old,m.files(p))
            self.assertEqual(r.get('version'),j.VERSION,r.get('detail'))
            self.assertNotEqual(r.get('status'),'draft')
            self.assertFalse('recovery294' in r.get('process',{}))
    def test_wrong_contract(self):
        self.attempt('pilot_5','T21',lambda p,a:a['models'][0].update(estimator='matching'))
    def test_reordered(self):
        self.attempt('pilot_3','T06',lambda p,a:a['results'][0].reverse())
    def test_other_formula(self):
        self.attempt('pilot-4','T03',lambda p,a:next(v for v in a['variables'] if v['name']=='roa').update(definition='期末或平均资产'))
    def test_scope(self):
        def modify(p,a):
            f=p/'evidence.csv'
            d=pd.read_csv(f,dtype={'firm_id':str})
            d.loc[10,'size']+=.1
            d.to_csv(f,index=False)
        self.attempt('pilot-4','T17',modify)
    def test_false_raw(self):
        def modify(p,a):
            f=p/'evidence.csv'
            d=pd.read_csv(f,dtype={'firm_id':str})
            d['cash']*=2
            d.to_csv(f,index=False)
        self.attempt('pilot_5','T20',modify)
    def test_infrastructure(self):
        for kind in ('network','api','infrastructure','grading_error'):
            self.assertFalse(c.failed_without_delivery(dict(execution='failed',failure_type=kind)))
        self.assertTrue(c.failed_without_delivery(dict(execution='timeout')))
    def test_original_version(self):
        self.assertEqual(j.judge293.VERSION,'course8-v2.9.3')
        p=m.RESULTS/'EconHarness/pilot_5/T21/output'
        self.assertEqual(j.judge293.score('T21',p)['status'],'wrong_task')

from pathlib import Path
if __name__=='__main__':unittest.main()
