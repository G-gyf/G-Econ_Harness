"""Row audit regression tests, no API or grader."""
import tempfile,unittest
from unittest.mock import patch
from pathlib import Path
import pandas as pd
import core,auto_audit,audit_bridge,bench_worker,frame_audit as fa

class Audit(unittest.TestCase):
    def test_release_source(self):
        raw=pd.DataFrame(dict(k=['A','B'],published=[1,4]))
        used=pd.DataFrame(dict(k=['B','A'],when=[3,1],published=[1,1]))
        check=fa.check('prediction',used,raw,released='published',cutoff='when',keys=['k'],inclusive=True)
        self.assertEqual((check['level'],check['future'],check['equal']),('FAIL',1,1))

    def test_missing_and_conflict(self):
        data=pd.DataFrame(dict(p=[None,3],c=[1,2]))
        check=fa.check('prediction',data,released='p',cutoff='c',inclusive=False)
        self.assertEqual((check['level'],check['unverified']),('FAIL',1))

    def test_time_boundary(self):
        d=pd.DataFrame(dict(a=['2023-01-31'],b=['2023-01-31']))
        for inclusive,expected in [(True,'PASS'),(False,'FAIL'),('false','WARN')]:
            check=fa.check('prediction',d,released='a',cutoff='b',inclusive=inclusive)
            self.assertEqual(check['level'],expected)

    def test_duplicate(self):
        d=pd.DataFrame(dict(id=[3,3]))
        self.assertEqual(fa.check('sample',d,d,keys=['id'])['level'],'WARN')

    def test_order_key(self):
        d=pd.DataFrame(dict(id=['003','3'],x=[5,4]))
        self.assertEqual(fa.check('sample',d,d.iloc[::-1],keys=['id'])['level'],'PASS')
        self.assertEqual(fa.check('sample',d.iloc[:1],d.iloc[1:],keys=['id'])['level'],'FAIL')

    def test_annual_gap(self):
        d=pd.DataFrame(dict(e=['a','b','a','a'],year=[2021,2021,2023,2024],v=[0,2,7,5]))
        final=d.iloc[[3,2]].assign(y=[-2,None])
        opts=dict(year='year',keys=['e'],value='v',result='y',periods=1,method='difference')
        res=fa.check('time',final,d,**opts)
        self.assertEqual((res['level'],res['missing_year']),('PASS',1))
        self.assertEqual(fa.check('time',final.fillna(0),d,**opts)['level'],'FAIL')
        growth=dict(opts,method='growth',periods=2)
        # The first row also reports a number despite missing 2022. That is a conflict.
        self.assertEqual(fa.check('time',final,d,**growth)['level'],'FAIL')
        self.assertEqual(fa.check('time',final.iloc[1:],d,**growth)['level'],'WARN')

    def test_identity_ambiguous(self):
        d=pd.DataFrame(dict(s=['a','a'],e=['1','2'],t=[2011,2011]))
        self.assertEqual(fa.check('identity',d,d,security='s',entity='e',year='t')['level'],'WARN')

    def test_tails_members(self):
        d=pd.DataFrame(dict(i=[1,2,3],x=[1,3,5]))
        opts=dict(keys=['i'],columns=['x'],by=[],lower=.25,upper=.75)
        self.assertEqual(fa.check('tails',d.iloc[1:2],d,**opts)['level'],'FAIL')
        self.assertEqual(fa.check('tails',d.iloc[1:2],d,**opts,subset=True)['level'],'PASS')
        self.assertEqual(fa.check('tails',d.assign(x=[2,3,4]).iloc[::-1],d,**opts)['level'],'PASS')

    def test_inferred_columns(self):
        df=pd.DataFrame(dict(firm_id=['x','y'],year=[2011,2011],model_id=['m','n'],
                             available_at=[1,4],decision_at=[3,3]))
        result=auto_audit._standard_rows(dict(rounds=1),df,'file.csv',['firm_id','year'],'共同样本作预测')
        self.assertEqual([x['result']['level'] for x in result],['WARN','WARN'])
        self.assertEqual(result[1]['result']['different'],1)
        self.assertFalse(auto_audit._standard_rows(dict(rounds=1),df,'f',None,'描述统计'))

    def test_incomplete(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            trial=root/'run'
            audit_bridge.prepare(trial,'audit_frame("sample",x,y,keys=["id"])')
            folder=trial/'tmp/frame_checks'
            (folder/'0.json').write_text('[]')
            def read():
                return audit_bridge.collect(root,trial,dict(rounds=1),lambda:60)
            self.assertEqual(read()[0]['result']['level'],'WARN')
            (folder/'0.json').write_text('{"kind":"sample","source":"../no.csv","options":{"keys":["id"]}}')
            (folder/'0-used.csv').write_text('id\n1\n')
            core.save(root/'inputs.json',{})
            self.assertIn('清单',read()[0]['result']['reason'])

    def test_optional_columns(self):
        self.assertEqual(fa.check('sample',pd.DataFrame(dict(i=[1])),None,keys=['i'])['level'],'WARN')
        self.assertEqual(fa.check('identity',pd.DataFrame(dict(i=[1])),None)['level'],'WARN')

    def test_export_roundtrip(self):
        with tempfile.TemporaryDirectory() as t:
            trial=Path(t)/'trial-1'
            source="""import pandas as pd
d=pd.DataFrame(dict(i=['01','01','01'],year=[2019,2020,2021],s=['X','X','Y'],v=[2,4,6]))
audit_frame('time',d.assign(x=[None,2,4]),d,keys=['i'],year='year',value='v',result='x',method='lag',periods=1)
audit_frame('identity',d.iloc[2:].assign(prev='X'),d,security='s',entity='i',year='year',periods=1,previous='prev')
audit_frame('sample',d,d.iloc[::-1],keys=['i','year'])
audit_frame('tails',d.assign(v=[3,4,5]),d,keys=['year'],by=['i'],columns=['v'],lower=.25,upper=.75)
audit_frame('prediction',d,released='v',cutoff='year',inclusive=False)
"""
            code=audit_bridge.prepare(trial,source)
            bench_worker.execute(trial,code,60)
            results=audit_bridge.collect(Path(t),trial,dict(rounds=1),lambda:60)
            self.assertEqual([r['result']['level'] for r in results],['PASS']*5,results)

    def test_restore_previous(self):
        with tempfile.TemporaryDirectory() as t:
            state=dict(rounds=2,lineage=[{}],pending_frame_checks=['sample'])
            checks=[]
            audit_bridge.attach(Path(t),Path(t),state,checks,lambda:60,True)
            self.assertFalse(checks)
            self.assertFalse(state['pending_frame_checks'])

CODE="""from __future__ import annotations
import pandas as pd,json
from pathlib import Path
d=pd.read_csv('data/news.csv')
used=d.loc[d['day']<5].copy()
audit_frame('prediction',used,'news.csv',released='release',cutoff='cut',keys=['id'],inclusive=False)
Path('output/answer.json').write_text(json.dumps({'total':int(used.x.sum())}))
Path('output/evidence.md').write_text('news.csv sum')
"""

class Integration(unittest.TestCase):
    def test_guard_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(core,'execute',bench_worker.execute):
            base=Path(tmp)
            src=base/'src'
            (src/'data').mkdir(parents=True)
            (src/'data/news.csv').write_text('id,day,release,cut,x\n1,2,3,5,13\n2,4,5,5,27\n')
            (src/'TASK.md').write_text('开盘前预测，严格使用公开信息','utf8')
            core.save(src/'task.json',dict(submission={}))
            steps=[dict(action='run_code',code=CODE),
                   dict(action='run_code',code='\n'.join(l for l in CODE.splitlines() if not l.startswith('audit_frame'))),
                   dict(action='patch_code',base=1,old="d['day']",new="d['release']",reason='使用公开时间'),
                   dict(action='finish')]
            root=core.start(src,base,core.scripted(steps),benchmark=True,replay=True)
            s=core.read(root/'state.json')
            self.assertEqual(s['status'],'checked')
            self.assertEqual(s['candidate_rounds'],[3])
            self.assertEqual(s['lineage'][0]['automatic_checks'][-1]['result']['equal'],1)
            self.assertEqual(s['lineage'][1]['automatic_checks'][-1]['result']['level'],'FAIL')
            self.assertEqual(s['lineage'][2]['automatic_checks'][-1]['result']['level'],'PASS')
            self.assertEqual(core.read(root/'output/answer.json')['total'],13)
            self.assertEqual(core.read(root/'replay-4/output/answer.json')['total'],13)
            self.assertEqual({x.name for x in (root/'output').iterdir()},{'analysis.py','answer.json','evidence.md'})
            self.assertEqual((root/'output/analysis.py').read_text('utf8').count('def audit_frame('),1)
