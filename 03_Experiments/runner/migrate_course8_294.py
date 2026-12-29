"""Only regrade the signed 2.9.3 cohorts. Never run submissions or agents."""
import csv,hashlib,json,math,sys,zipfile
from collections import Counter
import course8_resume as c
import course8_versions as v
m=c.m
dest=m.BASE/'reports/Course8_v294'
old=m.BASE/'reports/Course8_v293'
expected=m.read(old/'adjudication/proposal.json')
before=m.read(dest/'before.json')
def check_stage(home,stage,archive=None):
    s=m.read(stage/'summary.json')
    prior=m.read((archive or home)/'summary.json')
    if s['review'] or s['version_conflict'] or s['scoring_version']!=m.VERSION:
        raise ValueError('未通过新版汇总检查 '+str(s['review']))
    for r,prev in zip(s['rows'],prior['rows'],strict=True):
        k=r['id']
        assert prev['id']==k and prev['execution']==r['execution']
        decision=expected.get(home.parent.name+'/'+home.name+'/'+k)
        if decision:
            assert abs(r['objective_pct']-decision['objective_pct'])<1e-8
            assert abs(s['mean']-decision['mean_after'])<1e-8
            if decision['status']=='execution_zero':assert r['grading']=='execution_zero'
            else:assert r['format']==decision['format_score'] and r['grading']=='draft'
        else:
            for field in ('objective_pct','format','grading','parts','eligible'):
                assert r[field]==prev[field],(home,k,field)
def verify_backup():
    assert m.VERSION=='course8-v2.9.4' and len(expected)==10
    with zipfile.ZipFile(dest/'before.zip') as z:
        assert all(hashlib.sha256(z.read(k)).hexdigest()==sha for k,sha in before.items())
def migrate():
    verify_backup()
    cohorts=[m.read(f) for f in old.glob('*_pilot*.json')]
    for record in sorted(cohorts,key=lambda x:(not x.get('review'),x['agent'],x['batch'])):
        agent,name=record['agent'],record['batch']
        if record['state']!='updated':continue
        home=m.RESULTS/agent/name
        path=dest/(agent+'_'+name+'.json')
        batch=m.read(home/'batch.json')
        if path.exists():
            assert batch['scoring']==v.scoring(m.hashes(agent))
            continue
        assert batch['scoring']['version']=='course8-v2.9.3'
        state=v.validate(home,batch)
        assert {k:list(x) for k,x in state.items()}==record['hashes']
        for p in [home/'batch.json',home/'summary.json',*(home/k/'objective.json' for k in state)]:
            assert m.sha(p)==before[p.relative_to(m.old.project).as_posix()]
        archives=set(home.glob('history/*/*/manifest.json'))
        new=v.update(home,batch,display=False,check_stage=check_stage)
        archive,=set(home.glob('history/*/*/manifest.json'))-archives
        assert all(m.sha(archive.parent/p)==sha for p,sha in m.read(archive).items())
        after=v.validate(home,new)
        assert {k:x[:2] for k,x in state.items()}=={k:x[:2] for k,x in after.items()}
        s=m.read(home/'summary.json')
        m.put(path,dict(agent=agent,batch=name,archive=archive.parent.relative_to(home).as_posix(),
              hashes=after,mean=s['mean'],evaluated=s['evaluated'],answers=record['answers']))
        print(agent,name,s['evaluated'],s['mean'],s['review'],flush=True)
def verify():
    verify_backup()
    counts=Counter()
    batches=[]
    changes=[]
    details=[]
    versions={a:v.scoring(m.hashes(a)) for a in ['DeepSeek','EconHarness','WorkBuddy']}
    for p in sorted(m.RESULTS.glob('*/*/batch.json')):
        home=p.parent
        agent,name=home.parent.name,home.name
        prefix=home.relative_to(m.old.project).as_posix()+'/'
        rec=dest/(agent+'_'+name+'.json')
        if not rec.exists():
            assert m.read(old/rec.name)['state']!='updated'
            assert all(m.sha(m.old.project/k)==sha for k,sha in before.items() if k.startswith(prefix))
            batches.append([agent,name,'v1保留原版' if name=='pilot_1' else '未交卷，保留原状','','','','','',''])
            continue
        r=m.read(rec)
        archive=home/r['archive']
        assert all(m.sha(archive/k[len(prefix):])==sha for k,sha in before.items() if k.startswith(prefix))
        batch=m.read(p)
        prior=m.read(archive/'batch.json')
        assert batch['scoring']==versions[agent]
        assert v.snapshot_code(home,batch['scoring']['hashes'])==batch['scoring_code']
        assert all(batch.get(k)==prior.get(k) for k in ('version','hashes','execution_hashes','contracts','ids','source_code','question_hashes'))
        assert {k:list(x) for k,x in v.validate(home,batch).items()}==r['hashes']
        s=m.read(home/'summary.json')
        assert s['rows']==json.loads(json.dumps(c.report(home,batch,save=False,display=False)))
        check_stage(home,home,archive)
        baseline=m.read(archive/'summary.json')
        counts.update(dict(migrated=1,graded_answers=r['answers'],evaluated=s['evaluated'],pending=len(s['review']),
                           zero=len(s['execution_zeros']),errors=len(s['audit']['grading_error'])))
        batches.append([agent,name,'v2.9.4',s['planned'],s['evaluated'],baseline['mean'],s['mean'],','.join(s['execution_zeros']),r['archive']])
        for row in s['rows']:
            if row['execution']=='not_started':continue
            k=row['id']
            key=agent+'/'+name+'/'+k
            entry=[agent,name,k,row['execution'],row['grading'],row['objective_pct'],row['format']]
            details.append(entry)
            if key in expected:changes.append(entry)
    assert len(changes)==10 and counts['pending']==counts['errors']==0 and counts['migrated']==16
    for filename,header,rows in [('batches','模型 批次 处理 计划 已计分 原均分 新均分 执行零分 旧成绩归档',batches),
              ('scores','模型 批次 题号 执行 评分 折百分 格式分',details),('changes','模型 批次 题号 执行 评分 折百分 格式分',changes)]:
        with (dest/(filename+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(header.split());w.writerows(rows)
    m.put(dest/'audit.json',dict(version=m.VERSION,counts=counts,changes=changes))
    print(counts)
if __name__=='__main__':
    if sys.argv[1:]==['--apply']:migrate()
    verify()
