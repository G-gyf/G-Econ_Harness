"""Evidence-only grading for Course8 T09–16. No submission execution."""
import market27
from pathlib import Path
import json,math
import pandas as pd
import numpy as np
from tasks16 import NEW
from gold16 import gold,COLS
from judge_v2 import keymap,load,first,rows,KEYS,band,close
def required(n):
    if n>=15:return {'TRD_Mnth.csv':['Stkcd','Trdmnt','Mretwd']+(['Msmvosd'] if n==15 else [])}
    src={'上市公司基本信息.xlsx':['股票代码','统计截止日期','上市公司ID','首次上市日期'],
         'FS_Combas.xlsx':['A001000000','A001101000']+(['A002000000'] if n in (12,13) else [])}
    if n in (9,11,13,14):src['FS_Comins.xlsx']=['B002000000' if n==14 else 'B001101000']
    if n in (10,13,14):src['FS_Comscfd.xlsx']=['C001000000']
    return src
DETAIL={9:[7,6,5,7],10:[9,8,8],11:[4,4,3,4,4,6],12:[15,10],13:[2,2,2,2,2,4,4,4,3],14:[3,3,3,3,4,4,5],15:[5,6,4,6,7,7],16:[4,4,4,6,7,6,4]}
RESULT={9:[4,4,5,2,2,4,4,5],10:[2,2,4,5,5,6,6],11:[4,5,4,6,4,7],
        12:[1,1]+[1]*7+[1]*7+[3,2,2]+[.5]*14,13:[2,2,2,2,2,5]+[2]*3+[3]*3,
        14:[2,2,3,3,3,3,7,7],15:[3,3,7,7,5,5],16:[2,3,3,3,7,7,5]}
def policy(n):
    k=f'T{n:02}';_,_,keys,cols,fields,model=NEW[k]
    dw=dict(zip(cols,DETAIL[n]));rw=dict(zip(fields,RESULT[n]))
    assert len(dw)==len(cols) and len(rw)==len(fields) and sum(dw.values())==(25 if n<15 else 35) and sum(rw.values())==30
    return dw,rw
def evaluate(k,p):
    try:return assess(k,p)
    except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError,ArithmeticError) as e:
        return dict(status='review',pending=[str(e)],total=None)
def assess(k,p):
    n=int(k[1:]);_,_,keys,cols,fields,model=NEW[k]
    missing=[q for q in ('analysis.py','requirements.txt','evidence.md','answer.json','evidence.csv') if not (p/q).is_file()]
    pts={};issues=[];pending=[];notes={}
    def add(c,w,v):pts[c]=[w,round(float(v)*w,9)]
    try:a=load(p/'answer.json')
    except (ValueError,OSError):a={}
    if not isinstance(a,dict):a={}
    if a.get('task_id',k)!=k:return dict(status='wrong_task',total=None)
    if a.get('task_id')!=k or a.get('schema_version')!='0.1' or a.get('status')!='completed' or not all(isinstance(a.get(c),list) for c in KEYS[3:]):issues.append('结构')
    r=first(a,'results')
    raw=a.get('results')
    if isinstance(raw,dict):r=raw
    if isinstance(raw,list) and len(raw)==len(fields) and all(type(v) in (float,int,bool) for v in raw):
        r=dict(zip(fields,raw));issues.append('有序数组')
    src={s['file']:set(s['fields']) for s in rows(a,'sources') if isinstance(s.get('file'),str) and isinstance(s.get('fields'),list)}
    need=required(n)
    if market27.active(n):need["TRD_Mnth.csv"].extend(market27.FIELDS[n])
    if n in (12,13) and 'F011201A' in src.get('FI_T1.xlsx',set()):
        need['FS_Combas.xlsx'].remove('A002000000')
        need['FI_T1.xlsx']=['F011201A']
    if set(src)-set(need) and not all(set(v)<=src.get(f,set()) for f,v in need.items()):pending.append('替代来源待核')
    add('来源',5,np.mean([len(set(v)&src.get(f,set()))/len(v) for f,v in need.items()]))
    add('模型',5,first(a,'models').get('estimator')==model)
    op=next((z for z in rows(a,'operations') if z.get('type')=='outliers'),{})
    w=op.get('method','raw')
    if n>=15:w='raw'
    if w not in ('linear01','order01','order005','raw','year_linear01') or (n==13 and w=='year_linear01'):
        pending.append('方法未覆盖，暂列原值对照');w='raw'
    if market27.active(n):
        ref,targets=market27.reference(n)
        x,rr=ref.set_index(keys),list(targets.values())
    else:x,rr=gold(n,w)
    dw,rw=policy(n)
    csvok=True;ids=[0]*3
    try:
        t=pd.read_csv(p/'evidence.csv',dtype=str,keep_default_na=False)
        if set(t)!=set(keys+cols):csvok=False
        if t.empty or t[keys].eq('').any().any():raise ValueError('空键或空明细')
        if 'year' in keys:t.year=t.year.astype(int)
        if n<15:ids=keymap(t,k,a,p,notes)
        t=t.set_index(keys,verify_integrity=True)
        for c in cols:
            if c not in t:t[c]=np.nan
            if c!='match_id':
                t[c]=pd.to_numeric(t[c],errors='coerce')
                if not np.isfinite(t[c]).all():csvok=False
    except (ValueError,KeyError,OSError,AttributeError) as e:
        pending.append(str(e));csvok=False;ids=[0]*3;t=x.iloc[:0]
    z=t.reindex(x.index);common=len(x.index.intersection(t.index))
    notes.update(n=len(t),common=common,target=len(x),method=w)
    if n<15:add('身份',3,sum(ids)/3)
    add('成员F1',8 if n<15 else 11,2*common/(len(x)+len(t)))
    count=first(a,'samples').get('n')
    add('声明行数',1,type(count) is int and count==len(t)>0)
    add('实际行数',1,len(t)==len(x))
    add('证据登记',2,'evidence.csv' in (a.get('artifacts') or []) and len(t)>0)
    def agree(c):
        if c in ('match_id','treated','loss','negative','order','keep','uses','bucket'):return z[c].eq(x[c]).values
        return np.isclose(z[c].astype(float),x[c],rtol=1e-6,atol=1e-9)
    if n<15:
        before=gold(n,'raw')[0];cc=COLS[n].split()
        mask=~np.isclose(x[cc],before[cc],rtol=1e-6,atol=1e-9)
        correct=np.column_stack([agree(c) for c in cc])
        proof=op.get('bounds',{})
        def bounds(c):
            v=proof.get(c,[]) if isinstance(proof,dict) else []
            return isinstance(v,list) and len(v)==2 and close(v[0],min(x[c])) and close(v[1],max(x[c]))
        confirmed=w!='raw' and (correct[mask].any() if mask.any() else correct.all() and all(map(bounds,cc)))
        from tail_evidence import record
        record(mask,correct,confirmed)
        add('缩尾决策',5,confirmed)
        add('缩尾方法',2,(.5 if w in ('year_linear01','order005') else 1) if confirmed and set(op.get('columns') or [])==set(cc) else 0)
        add('缩尾执行',3,(correct[mask].mean() if mask.any() else correct.mean()) if confirmed else 0)
    for c,weight in dw.items():add('明细.'+c,weight,agree(c).mean())
    for c,target in zip(fields,rr):
        v=r.get(c)
        if isinstance(v,str):
            issues.append(c+'字符串')
            try:v=json.loads(v)
            except ValueError:pass
        if type(target) is float:
            valid=type(v) in (int,float) and math.isfinite(v)
            ratio=band(v,target) if valid else 0
        else:
            valid=type(v) is type(target);ratio=valid and v==target
        if not valid:issues.append(c+'类型或缺失')
        add('结果.'+c,rw[c],ratio)
    assert sum(a for a,b in pts.values())==90
    fmt=[int(not issues),int(csvok),int(not missing)]
    return dict(status='review' if pending else 'draft',version='course8-v2.1',points=pts,subtotal=round(sum(v for _,v in pts.values()),6),maximum=90,
        format_items=fmt,format_score=sum(fmt),issues=issues,missing=missing,pending=pending,notes=notes,reproduction='not_run',total=None)

