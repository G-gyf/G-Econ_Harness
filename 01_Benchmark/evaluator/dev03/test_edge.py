import tempfile,json
from pathlib import Path
import run,edge

for k,fields in {
    'Q13':['age_symbol','listing_symbol'],
    'Q15':['lag','growth'],
    'Q16':['annual_mean','firm_mean'],
    'Q17':['margin_symbol','roa_symbol'],
    'Q18':['primary','alternative']
}.items():
    a={j:j for j in run.tasks[k]['schema']['properties']}
    a.update(run.gold[k])
    if k=='Q18':a.update(primary='F050201B',alternative='F050202B')
    assert not run.score(k,a)['wrong']
    a[fields[0]]=a[fields[1]]
    assert run.score(k,a)['wrong']
for k,j in [('Q14','code_name'),('Q17','margin_code'),('Q18','primary')]:
    a={x:x for x in run.tasks[k]['schema']['properties']}
    a.update(run.gold[k])
    if k=='Q18':a['alternative']='F050202B'
    a[j]='3 invalid'
    assert j in run.score(k,a)['wrong']
for k,case in run.get(edge.keyfile).items():
    assert edge.hashes(edge.home/k)==case['files']
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)
        for ans,fail in [(case['answer'],False),(run.gold[k],True)]:
            (out/'answer.json').write_text(json.dumps(ans),'utf8')
            assert bool(run.grade_output(k,out,case['answer'])['wrong'])==fail
print('Open constraints and five controlled packs OK')
