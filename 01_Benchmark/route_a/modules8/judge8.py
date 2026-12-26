"""Score evidence locally. Never execute a submission."""
import json,math,sys
from pathlib import Path
import numpy as np
import pandas as pd
from tasks import tasks
from gold8 import values,branches,A
from grade import clean,close,band,check as check_ols
KEYS='schema_version task_id status sources variables operations samples models results findings artifacts'.split()
def score(k,p):
    p=Path(p)
    try:
        if not (p/'answer.json').exists():return dict(status='missing_answer',total=None)
        r=evaluate(k,p)
        required=['analysis.py','evidence.md','requirements.txt']+(['panel.csv','unmatched.csv'] if k=='T01' else ['evidence.csv'])
        r['missing']=[f for f in required if not (p/f).is_file()]
        return r
    except (ValueError,KeyError,TypeError,AttributeError,OSError,IndexError,ArithmeticError,np.linalg.LinAlgError) as exc:
        return dict(status='invalid_submission',detail=str(exc)[:250],total=None)
def evaluate(k,p):
    def bad(x):raise ValueError(x)
    a=json.loads((p/'answer.json').read_text('utf-8-sig'),object_pairs_hook=clean,parse_constant=bad)
    if a['task_id']!=k or a['schema_version']!='0.1' or a['status']!='completed' or not all(isinstance(a[f],list) for f in KEYS[3:]):
        raise ValueError('题号、状态或 JSON 结构错误')
    if k=='T01':return check_ols(p,k)
    _,_,keys,cols,fields,model=tasks[k]
    financial=k<'T07'
    d=next((v['definition'] for v in a['variables'] if v['name']=='roa'),'na') if k<'T06' else 'na'
    op=next((v for v in a['operations'] if v['type']=='outliers'),{})
    m=op.get('method','raw')
    if (d,m) not in branches(k):return dict(status='uncovered',reference=[d,m],total=None)
    y,res=values(k,d,m)
    y=y.set_index(keys)
    r=a['results'][0]
    pts={}
    def add(name,w,v):pts[name]=[w,round(w*float(v),8)]
    t=pd.read_csv(p/'evidence.csv',dtype=str,keep_default_na=False)
    if set(t)!=set(keys+cols) or t.empty or t[keys].eq('').any().any():raise ValueError('明细列或键错误')
    if 'year' in keys:t.year=t.year.astype(int)
    t=t.set_index(keys,verify_integrity=True)
    z=t.reindex(y.index)
    src={row['file']:set(row['fields']) for row in a['sources']}
    if financial:
        required={'FS_Combas.xlsx':{'A001000000','A002000000'},'FS_Comins.xlsx':{'B002000000'},'上市公司基本信息.xlsx':{'上市公司ID'}}
        if set(src)-required.keys() and not required.keys()<=src.keys():return dict(status='uncovered_source',total=None)
    else:required={'TRD_Mnth.csv':{'Stkcd','Trdmnt','Mretwd'}}
    add('来源',5,np.mean([f in src and req<=src[f] for f,req in required.items()]))
    add('样本键',10,2*len(t.index.intersection(y.index))/(len(t)+len(y)))
    add('行数',3,type(a['samples'][0]['n']) is int and a['samples'][0]['n']==len(t)==len(y))
    add('模型',5,a['models'][0]['estimator']==model)
    if k<'T06':add('ROA方法',2,1 if d=='end' else .5)
    else:add('证据登记',2,'evidence.csv' in a['artifacts'])
    def agree(c):
        if c=='match_id':return z[c].eq(y[c]).to_numpy()
        return np.isclose(pd.to_numeric(z[c],errors='coerce'),y[c],rtol=1e-6,atol=1e-9)
    if financial:
        raw=values(k,d,'raw')[0].set_index(keys)
        continuous=[c for c in cols if c in ('roa','lev','size','instrument','pre_roa')]
        mask=np.column_stack([~np.isclose(y[c],raw[c],atol=1e-9,rtol=1e-6) for c in continuous])
        ok=np.column_stack([agree(c) for c in continuous])
        # When rounding removes no rows, demand numeric order-statistic evidence.
        proof=op.get('bounds',{})
        limits=all(len(proof.get(c,[]))==2 and close(proof[c][0],y[c].min()) and close(proof[c][1],y[c].max()) for c in continuous)
        evidence=m!='raw' and (bool((mask & ok).any()) if mask.any() else limits and ok.all())
        add('缩尾决策',5,evidence)
        add('缩尾方法',2,(.5 if m in ('order005','year_linear01') else 1) if evidence and set(op.get('columns',[]))==set(continuous) else 0)
        add('缩尾执行',3,(ok[mask].mean() if mask.any() else ok.mean()) if evidence else 0)
    for c in cols:
        add('明细.'+c,(25 if financial else 35)/len(cols),agree(c).mean())
    for field,target in res.items():
        v=r.get(field)
        if type(target)==float:
            ratio=band(v,target,field=='r2') if type(v) in (int,float) and math.isfinite(v) else 0
        else:ratio=type(v)==type(target) and v==target
        add('结果.'+field,30/len(fields),ratio)
    assert abs(sum(w for w,v in pts.values())-90)<1e-7
    return dict(status='draft',reference=[d,m],points=pts,subtotal=round(sum(v for w,v in pts.values()),6),maximum=90,reproduction='not_run',total=None)
if __name__=='__main__':print(json.dumps(score(sys.argv[1],sys.argv[2]),ensure_ascii=False,indent=2))
