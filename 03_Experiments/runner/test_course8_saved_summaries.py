"""Rebuild candidate summaries outside the original result tree from frozen offline scores."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys,json
import course8_resume as c
from course8_grading import CURRENT
m=c.m
reports=m.BASE/'reports'
sys.path.insert(0,str(reports/'Course8_v29_offline'))
from replay import snapshot,read
def main():
    expected=read(reports/'Course8_v29_offline/before.json')
    original=snapshot()
    assert all(original[k]==v for k,v in expected.items() if '/output/' in k or k.endswith('/run.json'))
    result={}
    for agent,mean in [('DeepSeek',87.948268),('WorkBuddy',86.444397),('EconHarness',87.547063)]:
        home=c.home_of(agent,'pilot_6')
        batch=m.read(home/'batch.json')
        assert batch['scoring']['version']==m.VERSION=='course8-v2.9.4'
        with TemporaryDirectory() as temp:
            dest=Path(temp)/'candidate'
            dest.mkdir()
            for k in batch['ids']:
                score=read(home/k/'objective.json')
                assert score['version']==CURRENT.VERSION
                rec=read(home/k/'run.json')
                if rec['execution'] in m.delivery.CHECK_DELIVERY:
                    score['delivery']=m.delivery.assess(k,home/k/'output',rec,score)
                    assert score['delivery']['accepted'],score['delivery']
                m.put(dest/(k+'.json'),score)
            rows=c.report(home,batch,snapshot=dest,engine=CURRENT,display=False)
            s=m.read(dest/'reviewed_summary.json')
            assert s['scoring_version']==CURRENT.VERSION and not s['version_conflict']
            assert s['evaluated']==len(rows)==30 and abs(s['all_tasks']-mean)<1e-5
            assert s['audit']['limited']==(['T02','T26'] if agent=='WorkBuddy' else [])
            result[agent]=dict(mean=s['mean'],audit=s['audit'],scoring=s['scoring_version'])
    assert original==snapshot()
    print(json.dumps(dict(unchanged_files=len(expected),models=result),indent=2))
if __name__=='__main__':main()

