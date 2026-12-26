"""Seal and later verify the second-layer dev benchmark, independently of the agent under test."""
from regrade import *
from importlib.metadata import version
from platform import python_version
import os
seal=out/'freeze.json'
def inventory():
    c.inc.check_data()
    _,questions,scoring=c.versions.split(m.hashes('DeepSeek'))
    assert m.read(out/'grading.json')==dict(version=m.VERSION,hashes=scoring)
    pins={**questions,**scoring}
    for p in [runner/x for x in ('course8_increment.py','course8_compare.py','course8_versions.py','course8_resume.py',
              'modules_runner.py','course8_delivery.py','menu_ui.py','unified_menu.py','dev04.py')]+[project/'启动测评.cmd']:
        pins[key(p)]=sha(p)
    for p in m.read(bench/'manifest.json'):
        pins[key(m.DATA/p)]=sha(m.DATA/p)
    for p in ('paired.csv','verified_scores.csv','published.json','grading.json','before.json','before.zip','regrade.py','accept.py','publish.py','freeze.py'):
        pins[key(out/p)]=sha(out/p)
    assert len(m.tasks)==30
    contracts={k:c.versions.contract(k) for k in m.tasks}
    results_meta={}
    for rel,digest in m.read(out/'published.json').items():
        h=project/rel
        batch=m.read(h/'batch.json')
        assert batch['contracts']==contracts and sha(h/'batch.json')==digest
        assert batch['scoring']==m.read(out/'grading.json')
        c.versions.validate(h,batch)
        rows=c.report(h,batch,save=False,display=False)
        s=m.read(h/'summary.json')
        assert s['rows']==rows and s['scoring_version']==m.VERSION
        assert len(rows)==30 and abs(statistics.mean(r['objective_pct'] for r in rows)-s['all_tasks'])<1e-9
        assert all(r['total'] is None and r['reproduction']=='not_run' for r in rows)
        for f in ['summary.json','batch.json',batch['scoring_code']]:
            pins[key(h/f)]=sha(h/f)
        results_meta[rel]=s['all_tasks']
    for r in csv.DictReader((out/'verified_scores.csv').open(encoding='utf-8-sig')):
        f=out/'verified'/r['path']/(r['task']+'.json')
        assert sha(f)==r['snapshot']
        pins[key(f)]=r['snapshot']
    return dict(version=m.VERSION,contracts=contracts,baselines=results_meta,files=pins)
def create():
    assert not seal.exists()
    saved=m.read(out/'before.json')
    changed=[]
    for k,v in saved.items():
        if k.startswith('03_Experiments/results/Course8/'):
            f=project/k
            if sha(f)!=v['sha']:changed.append(k)
    assert set(changed)=={h+'/'+f for h in m.read(out/'published.json') for f in ['batch.json','summary.json']+[x+'/objective.json' for x in m.tasks]}
    print('PASS original result files',len([k for k in saved if k.startswith('03_Experiments/results/Course8/')]),'authorized changes',len(changed),flush=True)
    lock=inventory()
    for path in lock['files']:
        if path in saved and (path.startswith('01_Benchmark/') and not path.endswith('upstream27.py')):
            assert saved[path]['sha']==lock['files'][path],path
    lock['environment']=dict(python=python_version(),**{p:version(p) for p in ('numpy','pandas','scipy','statsmodels','openpyxl')})
    with zipfile.ZipFile(out/'frozen.zip','x',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for path in lock['files']:
            if not path.startswith(key(out)+'/'):z.write(project/path,path)
    lock['archive_sha256']=sha(out/'frozen.zip')
    with zipfile.ZipFile(out/'frozen.zip') as z:
        for f in z.namelist():assert hashlib.sha256(z.read(f)).hexdigest()==lock['files'][f]
    dump(seal,lock)
    (out/'freeze.sha256').write_text(sha(seal)+'  freeze.json\n','ascii')
def verify():
    assert sha(seal)==(out/'freeze.sha256').read_text().split()[0]
    lock=m.read(seal)
    assert lock['archive_sha256']==sha(out/'frozen.zip')
    current=inventory()
    assert all(lock[k]==v for k,v in current.items())
    print('PASS',lock['version'],len(lock['files']),'hashes',len(lock['contracts']),'tasks',lock['baselines'])
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Use Python without -O')
    if sys.argv[1:]==['--seal']:create()
    verify()
