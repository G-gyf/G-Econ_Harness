"""Automatic runtime evidence, off/on equivalence and guarded integration."""
import json,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
import pandas as pd
import core,bench_worker,runtime_observer as ro,evidence_policy as ep

def execute(code,topics,settings=None,extra=None):
    env={'pd':pd,**(extra or {})}
    program,recorder=ro.prepare(code,'synthetic.py',topics,settings)
    if recorder is not None:
        env[ro.NAME]=recorder
    exec(program,env)
    return env.get('answer'),recorder.report() if recorder else {}

class Observe(unittest.TestCase):
    def test_release(self):
        code="""q=pd.DataFrame(dict(published_at=[2,5,8],decision_at=[4,5,7],x=[7,8,9]))
answer=q.loc[q.x>7,'x'].sum()"""
        answer,trace=execute(code,['prediction'])
        self.assertEqual(answer,17)
        e=trace['events'][0]
        self.assertEqual((e['future'],e['equal'],e['n']),(1,1,2))
        self.assertTrue(e['flag'])
        self.assertEqual(answer,execute(code,[])[0])

    def test_cutoff(self):
        code="q=pd.DataFrame(dict(released=[1,3],x=[1,6])); answer=q.x.sum()"
        self.assertFalse(execute(code,['prediction'])[1]['events'])
        event=execute(code,['prediction'],dict(before_day=3))[1]['events'][0]
        self.assertTrue(event['flag'])
        self.assertEqual(event['strict'],1)

    def test_ambiguous(self):
        code="d=pd.DataFrame(dict(available_at=[8],cutoff=[5],asof=[8],v=[2])); answer=d.v.sum()"
        self.assertFalse(execute(code,['prediction'],dict(before_day=3))[1]['events'])

    def test_member_sets(self):
        code="""q=pd.DataFrame(dict(x=[1,None,5],y=[None,2,5]),index=['privateA','privateB','privateC'])
answer=q.x.mean()+q.y.mean()"""
        e=execute(code,['sample'])[1]
        self.assertNotIn('private',json.dumps(e))
        self.assertTrue(e['events'][1]['flag'])
        self.assertFalse(execute(code.replace('q.y.mean()','q.x.iloc[::-1].mean()'),['sample'])[1]['events'][1]['flag'])

    def test_fit(self):
        class Data:
            row_labels=pd.Index(['a','b'])
        class Model:
            data=Data()
            def fit(self):
                self.model=self
                return self
        Model.__module__='statsmodels.test_stub'
        _,trace=execute("m.fit(); m.data.row_labels=pd.Index(['c','b']); m.fit()",['sample'],extra={'m':Model()})
        self.assertTrue(trace['events'][-1]['flag'])

    def test_shift(self):
        code="""t=pd.DataFrame(dict(dept=['a','a','a'],yr=[2015,2017,2018],z=[3,4,8]))
answer=t.groupby('dept').z.shift().sum()"""
        self.assertTrue(execute(code,['time'])[1]['events'][0]['flag'])
        safe=code.replace('shift().sum()', 'shift().where(t.yr.diff().eq(1)).sum()')
        self.assertFalse(execute(safe,['time'])[1]['events'][0]['flag'])
        empty=code.replace('2015,2017,2018','2015,2017,2019').replace('[3,4,8]','[None,None,None]')
        self.assertFalse(execute(empty,['time'])[1]['events'])

    def test_clip(self):
        code="x=pd.DataFrame(dict(v=[2,4,8])); capped=x.v.clip(upper=5); answer=capped.sum()"
        result,obs=execute(code,['tails'])
        self.assertEqual(result,11)
        self.assertEqual(len(obs['events']),1)
        self.assertEqual(obs['events'][0]['changed'],1)

    def test_group(self):
        code="""x=pd.DataFrame(dict(ticker=['X','X'],company=[3,4],v=[2,6]))
answer=x.groupby('ticker').v.sum().max()"""
        result,obs=execute(code,['identity'])
        self.assertEqual(result,8)
        self.assertTrue(obs['events'][0]['flag'])

    def test_limits(self):
        code="d=pd.DataFrame(dict(x=[1,2])); answer=sum(d.x.mean() for _ in range(45))"
        answer,trace=execute(code,['sample'])
        self.assertEqual(answer,67.5)
        self.assertLessEqual(len(trace['events']),12)
        self.assertTrue(trace['limited'])
        with patch.object(ro,'MAX_ROWS',1):
            result,obs=execute(code,['sample'])
        self.assertEqual(result,answer)
        self.assertFalse(obs['events'])

    def test_once_and_collision(self):
        code="""class Stub:
    n=0
    def mean(self):
        self.n+=1
        return self.n
a=Stub()
answer=a.mean()"""
        self.assertEqual(execute(code,['sample'])[0],1)
        self.assertEqual(execute(ro.NAME+'=9\n'+code,['sample']),(1,{}))

    def test_unknown(self):
        with tempfile.TemporaryDirectory() as t:
            trial=Path(t)
            plan=ep.plan(trial,'共同样本',{'sample':1},'d.x.mean()',10)
            self.assertEqual(ep.read(trial,plan)['status'],'unavailable')
            (trial/'tmp/observed.json').write_text('{"events":[{"kind":"sample","flag":true,"raw":"private"}]}')
            self.assertEqual(ep.read(trial,plan)['status'],'invalid')
            self.assertEqual(ep.plan(trial,'共同样本',{'sample':1},'d.x.mean()',2)['status'],'budget')
            self.assertFalse(ep.plan(trial,'企业',{'identity':1},'d.groupby("x")',30)['topics'])

    def test_guarded(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(core,'execute',bench_worker.execute):
            base=Path(tmp)
            src=base/'src'
            (src/'data').mkdir(parents=True)
            (src/'data/events.csv').write_text('available_at,decision_at,weight\n3,4,7\n5,4,11\n')
            (src/'TASK.md').write_text('预测只用决策时点已公开的记录。','utf8')
            core.save(src/'task.json',{'submission':{}})
            code="""from __future__ import annotations
import pandas as pd,json
from pathlib import Path
d=pd.read_csv('data/events.csv')
value=int(d.weight.sum())
Path('output/answer.json').write_text(json.dumps(dict(total=value)))
Path('output/evidence.md').write_text('events.csv')
"""
            steps=iter([dict(action='run_code',code=code),
                dict(action='patch_code',base=1,old='d.weight.sum()',new="d.loc[d.available_at<=d.decision_at,'weight'].sum()",reason='核对公开时点'),
                dict(action='finish')])
            seen=[]
            def agent(ctx,left):
                seen.append(ctx['completion_review'])
                return next(steps)
            root=core.start(src,base,agent,benchmark=True,replay=True)
            self.assertEqual(core.read(root/'state.json')['status'],'checked')
            self.assertIn('时间边界',seen[1]['decision_review']['alerts'][0])
            self.assertNotIn('decision_review',seen[2])
            self.assertEqual(core.read(root/'output/answer.json')['total'],7)
            self.assertEqual(core.read(root/'replay-3/output/answer.json')['total'],7)
            self.assertNotIn(ro.NAME,(root/'output/analysis.py').read_text('utf8'))
            records=core.read(root/'research.json')['lineage']
            self.assertEqual([r['runtime_evidence']['events'][0]['flag'] for r in records],[True,False])
            self.assertFalse((root/'trial-1/tmp/frame_checks').exists())
