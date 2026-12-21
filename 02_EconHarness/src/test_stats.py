import unittest,tempfile,math
from core import *
from pipeline import fetch,registry
from stat_ops import _statistics
import pandas as pd

def setup(src):
    (src/'data').mkdir(parents=True)
    (src/'data/s.csv').write_text('year,x,y\n2024,1,9\n2024,2,6\n2024,2,6\n2024,9,1\n2025,100,4\n2025,,4\n','utf8')
    (src/'TASK.md').write_text('Annual statistics','utf8')
    save(src/'task.json',{'submission':{}})

def plan():
    steps=[dict(tool='load_dataset',args=dict(file='s.csv',name='raw'))]
    def add(tool,name,**kw):
        steps.append(dict(tool=tool,args=dict(source='raw',name=name,by=['year'],**kw)))
    for op in ['winsorize','trim']:
        add(op,op,columns=['x'],lower=.25,upper=.75)
    add('quantile','q',columns=['x'],probabilities=[.25,.5,.75])
    add('describe_table','desc',columns=['x','y'],ddof=1)
    add('group_statistics','stats',columns=['x'],metrics=['n','mean'],ddof=1)
    add('correlation','corr',columns=['x','y'],kind='spearman',missing='pairwise')
    add('rank_group','rank',column='x',variable='x',groups=2,ties='lower',rank='average')
    code="""from pathlib import Path
import json
for name,df in tables.items():
    df.to_csv('output/'+name+'.csv',index=False)
Path('output/answer.json').write_text(json.dumps(dict(mean=float(tables['stats'].iloc[0]['mean']),kept=len(tables['trim']))),'utf8')
Path('output/evidence.md').write_text('Annual groups, nonmissing mean, trim x outside linear p25/p75; missing x retained.','utf8')
"""
    return scripted([dict(action='execute_plan',steps=steps),
        dict(action='run_code',datasets=[s['args']['name'] for s in steps[1:]],code=code),dict(action='finish')])

class Statistics(unittest.TestCase):
    def test_portable(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'src'
            setup(src)
            p=start(src,Path(d)/'runs',plan(),replay=True)
            self.assertEqual(read(p/'state.json')['status'],'checked')
            self.assertEqual(check(p/'output'),dict(mean=3.5,kept=4))
            files=list((p/'output').glob('*.csv'))
            self.assertEqual(len(files),7)
            for file in files:
                self.assertEqual(digest(file),digest(p/'replay-3/output'/file.name))
            self.assertEqual(fetch(p,'winsorize').x[:4].tolist(),[1.75,2,2,3.75])
            self.assertEqual(registry(p)['trim']['affected_rows'],2)
            self.assertEqual(fetch(p,'q').value[:3].tolist(),[1.75,2,3.75])
            self.assertEqual(fetch(p,'rank').x_group[:4].tolist(),[1,1,1,2])
            self.assertEqual(fetch(p,'rank').x_rank[:4].tolist(),[1,2.5,2.5,4])
            self.assertTrue(pd.isna(fetch(p,'desc').iloc[2].sd))
            self.assertAlmostEqual(fetch(p,'corr').iloc[1].correlation,-1.)
    def test_order(self):
        df=pd.DataFrame(dict(x=[1,2,3,4,5],y=[2,1,3,5,4]))
        for cols in [['x','y'],['y','x']]:
            t,f=_statistics(df,'trim',cols,[],dict(lower=.25,upper=.75))
            self.assertEqual(t.x.tolist(),[3])
            self.assertEqual(f['affected_rows'],4)
    def test_corr(self):
        df=pd.DataFrame(dict(x=[1,2,3,None],y=[2,4,6,8],z=[1,1,None,1]))
        for mode,n in [('pairwise',3),('listwise',2)]:
            t,_=_statistics(df,'correlation',list(df),[],dict(kind='pearson',missing=mode))
            self.assertEqual(t.iloc[1].n,n)
            self.assertAlmostEqual(t.iloc[1].correlation,1)
            self.assertTrue(pd.isna(t.iloc[2].correlation))
    def test_null(self):
        df=pd.DataFrame(dict(x=[None,None]))
        t,_=_statistics(df,'describe_table',['x'],[],dict(ddof=1))
        self.assertEqual(t.iloc[0].n,0)
        self.assertTrue(pd.isna(t.iloc[0]['mean']))
        for op in ['winsorize','trim']:
            t,_=_statistics(df,op,['x'],[],dict(lower=.1,upper=.9))
            self.assertEqual(len(t),2)
    def test_invalid(self):
        df=pd.DataFrame(dict(x=[2,2,2]))
        with self.assertRaises(ValueError):
            _statistics(df,'winsorize',['x'],[],dict(lower=.9,upper=.1))
        with self.assertRaises(ValueError):
            _statistics(df,'quantile',['x'],[],dict(probabilities=[25]))
        for ties,target in [('lower',1),('upper',4)]:
            t,_=_statistics(df,'rank_group',['x'],[],dict(groups=4,rank='dense',ties=ties,variable='v'))
            self.assertEqual(t.v_group.tolist(),[target]*3)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        src=Path(d)
        setup(src)
        p=start(src,Path(__file__).parent/'runs',plan(),replay=True)
        print(p.name,read(p/'state.json')['status'])

