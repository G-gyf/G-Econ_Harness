from backup import *
import csv,sys,statistics
sys.path.insert(0,str(runner))
import course8_resume as c
m=c.m
def write_csv(name,rows):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
def run():
    c.inc.check_data()
    known=json.loads((out/'before.json').read_text('utf8'))
    folders=[p.parent for p in results.glob('*/*/batch.json')]
    folders+= [p.parent for p in results.glob('*/pilot_6/history/*/*/batch.json') if list(p.parent.glob('T*/output/answer.json'))]
    rows=[]
    reuse={}
    signature=c.versions.scoring(m.hashes())
    for home in sorted(folders,key=lambda p:(p.name!='pilot_6',len(p.parts),str(p))):
        b=m.read(home/'batch.json')
        if not list(home.glob('T*/output/answer.json')):continue
        c.inc.verify(home,b)
        rel=home.relative_to(results)
        for answer in sorted(home.glob('T*/output/answer.json')):
            d=answer.parents[1]
            k=d.name
            rec=m.read(d/'run.json')
            assert rec['id']==k and rec['agent']==b['agent'] and k in b['ids']
            for f in [d/'run.json',d/'objective.json',*answer.parent.rglob('*')]:
                if f.is_file() and '__pycache__' not in f.parts:assert known[key(f)]['sha']==sha(f),f
            old=m.read(d/'objective.json')
            cachekey=(k,json.dumps(rec.get('inputs'),sort_keys=True),c.inc.submission_hash(answer.parent))
            if cachekey in reuse and rec['execution']=='completed':
                s=reuse[cachekey]
            else:
                s=m.regrade_saved(k,answer.parent,rec)
                if rec['execution']=='completed':reuse[cachekey]=s
            assert s.get('status')!='scoring_error',(d,s)
            if s.get('subtotal')!=None and s.get('maximum')==90:
                assert abs(sum(x for x,y in s['points'].values())-90)<1e-6
                assert abs(sum(y for x,y in s['points'].values())-s['subtotal'])<1e-6
                assert all(-1e-7<=y<=x+1e-7 for x,y in s['points'].values())
            active=len(rel.parts)==2
            eligible=rec['execution']=='completed' or s.get('delivery',{}).get('accepted',False)
            valid=s.get('status')=='draft' and not s.get('pending') and not s.get('missing') and s.get('subtotal')!=None
            target=out/'verified'/rel/(k+'.json')
            target.parent.mkdir(exist_ok=True,parents=True)
            m.put(target,s)
            row=dict(path=rel.as_posix(),task=k,active=active,execution=rec['execution'],eligible=eligible,
                     status=s['status'],form=s.get('task_form'),original=old.get('subtotal'),raw=s.get('subtotal'),
                     score=s['subtotal']/.9 if valid and eligible else None,format=s.get('format_score'),
                     pending=' | '.join(s.get('pending',[])),diagnostics=' | '.join(s.get('diagnostics',[])),
                     source=sha(answer),run=sha(d/'run.json'),snapshot=sha(target))
            rows.append(row)
            if active and home.name=='pilot_6':
                print(b['agent'],k,row['score'],row['pending'],flush=True)
        print('checked',rel,len(rows),flush=True)
        write_csv('verified_scores.csv',rows)
    assert len(rows)==len(list(results.glob('*/*/T*/output/answer.json')))+len(list(results.glob('*/pilot_6/history/*/*/T*/output/answer.json')))
    assert signature==c.versions.scoring(m.hashes())
    dump(out/'grading.json',signature)
    print('PASS',len(rows))
if __name__=='__main__':run()
