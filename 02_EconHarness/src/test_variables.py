import unittest,tempfile
from core import *
from variables import _derive
from pipeline import fetch
import pandas as pd

def setup(src):
    (src/'data').mkdir(parents=True)
    (src/'data/p.csv').write_text('id,year,x,d\nA,2024,150,15\nB,2023,0,1\nA,2021,90,10\nB,2024,20,2\nA,2023,100,20\nC,2023,,1\nC,2024,4,1\n','utf8')
    (src/'TASK.md').write_text('Calculate ratio, lag, lead, difference and annual growth','utf8')
    save(src/'task.json',{'submission':{}})

def plan():
    steps=[dict(tool='load_dataset',args=dict(file='p.csv',name='raw')),
           dict(tool='construct_variable',args=dict(source='raw',name='v',variable='ratio',formula='d / x',zero='na',missing='na'))]
    source='v'
    for method in ('lag','lead','difference','growth'):
        steps.append(dict(tool='panel_change',args=dict(source=source,name=method,variable=method,column='x',
                     entity=['id'],year='year',method=method,periods=1,zero='na',missing='na')))
        source=method
    code="""import json
from pathlib import Path
df=tables['growth']
df.to_csv('output/panel.csv',index=False)
Path('output/answer.json').write_text(json.dumps(dict(valid=int(df.growth.count()),growth=float(df.growth.mean()))),'utf8')
Path('output/evidence.md').write_text('p.csv: x(t)/x(t-1)-1, exact company-year pairs. Missing or zero bases excluded.','utf8')
"""
    return scripted([dict(action='execute_plan',steps=steps),dict(action='run_code',datasets=['growth'],code=code),dict(action='finish')])

class Variables(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.src=self.base/'src'
        setup(self.src)
        self.df=pd.read_csv(self.src/'data/p.csv',dtype='string')

    def panel(self,df,method,periods=1):
        return _derive(df,'out',method,'na','na',column='x',entity=['id'],year='year',periods=periods)

    def test_replay(self):
        p=start(self.src,self.base,plan(),replay=True)
        self.assertEqual(read(p/'state.json')['status'],'checked')
        self.assertEqual(check(p/'output'),{'valid':1,'growth':.5})
        self.assertEqual(digest(p/'output/panel.csv'),digest(p/'replay-3/output/panel.csv'))
        df=fetch(p,'growth')
        self.assertEqual(df.loc[0,'lag'],100)
        self.assertEqual(df.loc[4,'lead'],150)
        self.assertEqual(df.loc[3,'difference'],20)
        self.assertEqual(df.loc[4,'ratio'],.2)
        self.assertTrue(pd.isna(df.loc[4,'lag']))
        self.assertEqual(read(p/'research.json')['computed']['v']['formula'],'d / x')
        m=pipeline.registry(p)['growth']
        self.assertEqual((m['zero_rows'],m['no_target_year'],m['target_value_missing']),(1,4,1))
    def test_year(self):
        df,stats=self.panel(self.df,'lag',2)
        self.assertEqual(df.loc[4,'out'],90)
        for bad in ['2023.5','bad',None]:
            t=self.df.copy()
            t.loc[0,'year']=bad
            with self.assertRaises(ValueError):
                self.panel(t,'lag')
        with self.assertRaises(ValueError):
            self.panel(pd.concat([self.df,self.df]),'lag')
        with self.assertRaises(ValueError):
            self.panel(self.df,'lead',0)
    def test_permutation(self):
        for method in ('lag','lead','difference','growth'):
            a,_=self.panel(self.df,method)
            b,_=self.panel(self.df.sample(frac=1,random_state=7),method)
            pd.testing.assert_frame_equal(a,b.sort_index())
        with self.assertRaises(ValueError):
            _derive(self.df,'z','formula','na','error',formula='x/0')

    def test_expression(self):
        def calc(expr,zero='na',missing='na'):
            return _derive(self.df,'z','formula',zero,missing,formula=expr)
        df,_=calc('-(x-d) / (2 * d)')
        self.assertEqual(df.loc[0,'z'],-4.5)
        for expr in ['x.sum()', 'x ** 2','unknown','x[1]']:
            with self.assertRaises(ValueError):
                calc(expr)
        with self.assertRaises(ValueError):
            calc('d/x','error')
        with self.assertRaises(ValueError):
            calc('x+d','na','error')
        with self.assertRaises(ValueError):
            _derive(self.df,'x','formula','na','na',formula='d')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        src=Path(d)
        setup(src)
        p=start(src,Path(__file__).parent/'runs',plan(),replay=True)
        print(p.name,read(p/'state.json')['status'])

