"""Offline controller tests with a temporary copy of one reference delivery."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import shutil
import modules_runner as m,course8_resume as c,course8_review as review,unified_menu
import judge27 as j
import pandas as pd

def blocked(f,*args):
    try:f(*args)
    except ValueError:return
    raise AssertionError('expected refusal')

def main():
    with TemporaryDirectory() as tmp,patch.object(c,'RESULTS',Path(tmp)):
        home=Path(tmp)/'DeepSeek'/'example'
        k='T17'
        p=home/k/'output'
        shutil.copytree(m.ROOT/'private/batch30/T17/linear01',p)
        for name in ('analysis.py','requirements.txt','evidence.md'):(p/name).touch()
        (p/'evidence.md').write_text('Offline test evidence',encoding='utf8')
        t=pd.read_csv(p/'evidence.csv',dtype={'firm_id':str})
        t.iloc[:-75].to_csv(p/'evidence.csv',index=False)
        op=home/k/'objective.json'
        batch=dict(agent='DeepSeek',version=m.VERSION,ids=[k],hashes=m.hashes())
        m.put(home/'batch.json',batch)
        m.prepare(k,home/'fixture')
        m.put(home/k/'run.json',dict(agent='DeepSeek',execution='completed',id=k,inputs=m.files(home/'fixture')))
        b=j.score(k,p)  # Historical review remains usable after the upgrade.
        assert b['status']=='review' and b['subtotal']<b['before_cap']
        blocked(j.finalize,b,[1,3,3])
        m.put(op,b)
        digest=m.sha(op)
        assert c.report(home,batch)[0]['objective_pct'] is None
        blocked(review.record,home,k,op,digest,'accept','')
        blocked(review.record,home,k,op,'old','accept','test')
        def choose(*args):
            with patch('builtins.input',side_effect=['2','1',*args]):unified_menu.launch()
        choose('6','example','0',k,'1','测试保留上限')
        resolved=review.effective(home,k,op)
        assert resolved['subtotal']==b['subtotal'] and resolved['status']=='draft'
        assert j.finalize(resolved,[1,3,3])['total']>0
        choose('5','example')
        archive,=list((home/'history'/j.VERSION).iterdir())
        assert m.sha(archive/k/'objective.json')==digest
        assert list((archive/k/'reviews'/k).glob('*.json'))
        assert m.read(home/'summary.json')['evaluated']==1
        auto=m.read(op)
        assert auto['diagnostics'] and not auto['pending'] and auto['subtotal']<=auto['before_cap']
        assert auto['version']==m.VERSION
        # Reopen an independent historical snapshot to exercise legacy waivers.
        snapshot=home/'offline'/'9999999999999999999'
        snapshot.mkdir(parents=True)
        m.put(snapshot/(k+'.json'),b)
        m.put(snapshot/'summary.json',dict(rows=[]))
        choose('6','example','1',k,'2','测试解除上限')
        restored=review.effective(home,k,snapshot/(k+'.json'))
        assert restored['subtotal']==b['before_cap']
        assert m.read(snapshot/'reviewed_summary.json')['evaluated']==1
        assert m.read(op)==auto and m.read(home/'summary.json')['evaluated']==1
        (p/'evidence.md').write_text('changed')
        blocked(review.effective,home,k,snapshot/(k+'.json'))
        blocked(review.record,home,k,op,digest,'accept','changed')
        blocked(c.report,home,m.read(home/'batch.json'),False)
        assert j.same(1+1e-7,1.,13) and not j.same(1.00001,1.,13)
        assert not j.same(True,1,13)
        print('PASS review, menus, stale answer, waiver, immutable scores and finalization')
if __name__=='__main__':main()
