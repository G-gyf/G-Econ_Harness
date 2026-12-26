"""Read-only paired comparison. Never combine scores from different inputs or rubrics."""
import csv
import hashlib
import json
import statistics
import time
import course8_resume as c
import menu_ui as ui

def fingerprint(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest() if data else ''


def load(agent,name):
    c.check_name(agent,name)
    home=c.home_of(agent,name)
    batch=c.m.read(home/'batch.json')
    if batch['agent']!=agent:raise ValueError('批次模型不符')
    grading=batch.get('scoring',{})
    rows={}
    for r in c.report(home,batch,save=False,display=False):
        k=r['id']
        path=home/k/'run.json'
        rec=c.m.read(path) if path.exists() else {}
        rows[k]=dict(model=agent,batch=name,version=r['version'],form=r['task_form'],
            inputs=fingerprint(rec.get('inputs')),rubric=fingerprint(grading.get('hashes')),
            execution=fingerprint(batch.get('execution_hashes') or batch.get('hashes')),
            inherited=r['inherited'],state=r['execution'],grade=r['grading'],score=r['objective_pct'],
            format=r['format'],reproduction=r['reproduction'],seconds=r['seconds'],
            notes=' | '.join(r['pending'] or r['missing'] or r['diagnostics'] or []))
    return rows


def compare(agent,name,other,target,*,dest=None):
    a=load(agent,name)
    b=load(other,target)
    rows=[]
    pairs=[]
    for k in sorted(a.keys()|b.keys()):
        left,right=a.get(k,{}),b.get(k,{})
        reason=''
        if left.get('score') is None or right.get('score') is None:reason='缺少可用成绩'
        elif not left['inputs'] or left['inputs']!=right['inputs']:reason='题包不同或不明'
        elif (not left['version'] or left['version']!=right['version'] or
              not left['rubric'] or left['rubric']!=right['rubric']):reason='评分指纹不同或不明'
        if not reason:pairs.append((left['score'],right['score']))
        rows.append(dict(task=k,excluded=reason,difference=None if reason else left['score']-right['score'],
                         **{'A_'+key:v for key,v in left.items()},**{'B_'+key:v for key,v in right.items()}))
    dest=dest or c.m.BASE/'reports'/'Course8_pairs'
    dest.mkdir(exist_ok=True,parents=True)
    f=dest/(str(time.time_ns())+'.csv')
    with f.open('x',encoding='utf-8-sig',newline='') as fp:
        writer=csv.DictWriter(fp,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)
    print('共同可比',len(pairs),'/',len(rows),'题，未配对行见导出文件')
    if pairs:
        x,y=map(statistics.mean,zip(*pairs))
        print(ui.label(agent),name,ui.number(x),ui.label(other),target,ui.number(y),'客观折百分差',ui.number(x-y))
    print('明细',f)
    return f
