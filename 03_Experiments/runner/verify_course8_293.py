"""Verify every current row against the migration records. Does not change batches."""
import json,csv,zipfile
from collections import Counter
from migrate_course8_293 import dest,m,c,v
def audit():
    assert m.VERSION=='course8-v2.9.3'
    original=m.read(dest/'before.json')
    changes=[]
    items=[]
    reviews=[]
    rows=[]
    counts=Counter()
    current={a:v.scoring(m.hashes(a)) for a in ('DeepSeek','WorkBuddy','EconHarness')}
    with zipfile.ZipFile(dest/'before.zip') as z:
        for p in sorted(m.RESULTS.glob('*/*/batch.json')):
            home=p.parent
            prefix=home.relative_to(m.old.project).as_posix()+'/'
            name=home.name
            agent=home.parent.name
            batch=m.read(p)
            rec=m.read(dest/(agent+'_'+name+'.json'))
            records=list(home.glob('T*/run.json'))
            answer_count=len(list(home.glob('T*/output/answer.json')))
            counts['batches']+=1
            counts['planned']+=len(batch['ids'])
            counts['runs']+=len(records)
            counts['answers']+=answer_count
            counts['not_started']+=len(batch['ids'])-len(records)
            if rec['state']=='updated':
                assert batch['scoring']==current[agent]
                assert {k:list(x) for k,x in v.validate(home,batch).items()}==rec['hashes']
                old=json.loads(z.read(prefix+'batch.json'))
                for field in ('version','hashes','execution_hashes','question_hashes','contracts','source_code','ids'):
                    assert old.get(field)==batch.get(field)
                s=m.read(home/'summary.json')
                assert not s['version_conflict'] and s['scoring_version']==m.VERSION
                assert not s['audit']['grading_error']
                assert s['rows']==json.loads(json.dumps(c.report(home,batch,save=False,display=False)))
                archive=home/rec['archive']
                for k,sha in original.items():
                    if k.startswith(prefix):assert m.sha(archive/k[len(prefix):])==sha,k
                counts['migrated']+=1
                counts['graded_answers']+=answer_count
                counts['evaluated']+=s['evaluated']
                counts['zero']+=len(s['execution_zeros'])
                counts['review']+=len(s['review'])
                counts['retry']+=len(s['retry'])
                for r in s['rows']:
                    k=r['id']
                    if r['execution']=='not_started':continue
                    d=home/k
                    b=m.read(d/'objective.json')
                    before=json.loads(z.read(prefix+k+'/objective.json')) if prefix+k+'/objective.json' in original else {}
                    if (d/'output/answer.json').is_file():
                        assert b['version']==m.VERSION and b['task_id']==k
                        if before.get('version')=='course8-v2.9.2':
                            if before.get('subtotal')!=b.get('subtotal'):changes.append([agent,name,k,before.get('subtotal'),b.get('subtotal')])
                            else:counts['unchanged292']+=1
                    items.append([agent,name,k,r['execution'],r['grading'],before.get('version'),before.get('subtotal'),b.get('subtotal'),r['objective_pct'],' | '.join(map(str,r.get('pending') or []))])
                    if k in s['review']:reviews.append(items[-1])
                rows.append([agent,name,'正式切换',len(records),answer_count,s['evaluated'],s['mean'],','.join(s['review']),','.join(s['execution_zeros']),rec['archive']])
            else:
                for k,sha in original.items():
                    if k.startswith(prefix):assert m.sha(m.old.project/k)==sha,k
                label=rec['reason']
                if batch.get('version')=='course8-v1':
                    legacy=m.read(dest/('legacy-'+agent+'.json'))
                    assert len(legacy)==answer_count and all(v['same'] for v in legacy.values())
                    counts['legacy']+=len(legacy)
                    label='v1 原版复算一致，单列'
                elif answer_count:
                    raise ValueError('存在未处置答卷 '+agent+' '+name+' '+label)
                rows.append([agent,name,label,len(records),answer_count,None,None,None,None,None])
    assert counts['answers']==counts['graded_answers']+counts['legacy']
    def write(file,header,entries):
        with (dest/file).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f)
            w.writerow(header.split())
            w.writerows(entries)
    write('batches.csv','模型 批次 处置 运行记录 原卷 已计分 客观均分 待核 执行零分 原成绩归档',rows)
    header='模型 批次 题号 执行状态 评分状态 原评分版本 原小计 新小计 折百 待核原因'
    write('scores.csv',header,items)
    write('pending.csv',header,reviews)
    m.put(dest/'audit.json',dict(counts=counts,changes_from_292=changes))
    print(counts,changes)
    for r in rows:print(*r[:9])
if __name__=='__main__':audit()
