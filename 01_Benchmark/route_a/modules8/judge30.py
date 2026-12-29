"""Static Course8 B grading for the two final development batches."""
from contextvars import ContextVar
provisional_source=ContextVar("course8_source_review",default=None)
import market27
import json,math
from pathlib import Path
import numpy as np
import pandas as pd
from gold30 import CONT,ALT,MARKET,NEW,gold,main,methods,panel
from judge_v2 import KEYS,load,first,rows,band

# Relative weights in published column order. Each block is independently normalized.
DETAIL={
17:[6,5,4,6,4],18:[5,5,7,8],19:[4,4,3,3,3,4,4],20:[8,8,9],
21:[4,2,8,6,5],22:[5,3,3,4,3,4,3],23:[4,4,5,9,3,4,6],
24:[4,4,4,5,5,5,8],25:[4,4,4,6,7],26:[6,7,5,7],27:[4,4,3,3,3,4,4],
28:[5,4,4,5,7],29:[3,6,3,3,3,3,2,2],30:[4,4,3,4,2,2,6,5,5]}
RESULT={
17:[4,4,6,6,5,5],18:[3,6,6,4,4,7],19:[6,4,6,6,2,4,2],20:[2]*8+[5,2,2,2,3],
21:[2,3,3,6,8,4,4],22:[3,3,3,4,4,3,3,3,4],23:[2,3,3,3,6,8,5],
24:[2,2]+[1.5]*6+[3,4,5,1,4],25:[2,2,2,4,4,4,5,5,2],
26:[3,1,1]+[3,1,1]*3+[3,3,4],27:[2,3,2,3,3,2]*2,28:[6,5,5,6,4,4],
29:[3,3,5,4,5,4,6],30:[5,4,6,6,5,2,2]}
DISCRETE=set('negative high cohort control treated censored pairs common post clean contaminated eligible pool original_weight'.split())
DERIVED=set('synthetic gap fitted resid latent observed marginal beta alpha slope g0 g1 g2 fit_lev fit_growth pre post ratio ar car1 car3'.split())
def policy(n):
    _,_,_,cols,fields,_=NEW[f'T{n}']
    def distribute(names,relative,total):
        assert len(names)==len(relative) and len(set(names))==len(names)
        return {c:w*total/sum(relative) for c,w in zip(names,relative)}
    return distribute(cols,DETAIL[n],35 if n in MARKET else 25),distribute(fields,RESULT[n],30)
def required(n,alt=False):
    if n==30:return {'TRD_Index.csv':['Indexcd','Trddt','Retindex'],'TRD_Dalyr.csv':['Stkcd','Trddt','Dretwd','Dnshrtrd']}
    if n in MARKET:return {'TRD_Mnth.csv':['Stkcd','Trdmnt','Mretwd']}
    fields=['A001000000']
    src={'上市公司基本信息.xlsx':['股票代码','统计截止日期','上市公司ID','首次上市日期'],'FS_Combas.xlsx':fields}
    if n in (18,19,20,21,25,28,29):fields.append('A001101000')
    if n in (18,20,26):fields.append('A001212000')
    if n in ALT:
        if alt:src['FI_T1.xlsx']=['F011201A']
        else:fields.append('A002000000')
    if n in (17,19,25,26,27):src['FS_Comins.xlsx']=['B001101000']
    if n in (17,18,22,25,27):src['FS_Comscfd.xlsx']=['C001000000']
    return src
def identity(t,n,a,p):
    h=panel(False)
    bycode={(code,y):i for (i,y),code in h.Stkcd.items()}
    byid={(i,y):i for i,y in h.index}
    mode=a.get('entity_key',{}).get('type','auto')
    maps={'company_id':byid,'stock_code':bycode}
    keys=list(zip(t.firm_id,t.year))
    if mode=='auto':
        modes=[k for k,m in maps.items() if any(key in m for key in keys)]
        if len(modes)>1:raise ValueError('标识歧义')
        mode=modes[0] if modes else 'company_id'
    if mode=='custom_id':
        m=maps[mode]={}
        for r in pd.read_csv(p/'entity_map.csv',dtype=str).itertuples():
            k=(r.custom_id,int(r.year))
            if k in m or (r.company_id,k[1]) not in byid:raise ValueError('自编编号映射错误')
            m[k]=r.company_id
    lookup=maps[mode]
    ids=[lookup.get(key,'?'+key[0]) for key in keys]
    def valid(key,i):
        code,y=key
        if (i,y) not in byid:return False
        if n in (20,28,21,29):years=range(2018 if n in (20,28) else 2016,2026)
        elif n==18:years=[2017,y-1,y]
        else:
            depth=3 if n in (19,27) else 1
            if n==25 and all((i,y-j) in byid for j in range(5)):depth=4
            years=range(y-depth,y+1)
        return all(lookup.get((code,j))==i for j in years)
    t['firm_id']=ids
    return np.mean([((i,key[1]) in byid)+int(valid(key,i))+int(not i.startswith('?')) for key,i in zip(keys,ids)])/3
def assess(k,p):
    n=int(k[1:]);_,_,keys,cols,fields,model=NEW[k]
    a=load(p/'answer.json')
    if a.get('task_id',k)!=k:return dict(status='wrong_task',total=None)
    src={s['file']:set(s['fields']) for s in rows(a,'sources') if isinstance(s.get('fields'),list)}
    alt=n in ALT and 'F011201A' in src.get('FI_T1.xlsx',set()) and 'A002000000' not in src.get('FS_Combas.xlsx',set())
    if n in ALT and 'F011201A' in src.get('FI_T1.xlsx',set()) and 'A002000000' in src.get('FS_Combas.xlsx',set()):
        choice=a.get('lev_source')
        if choice not in ('indicator','balance'):raise ValueError('两种杠杆来源，需核对实际口径')
        alt=choice=='indicator'
    need=required(n,alt)
    if market27.active(n) and n!=30:need["TRD_Mnth.csv"].extend(market27.FIELDS[n])
    if provisional_source.get()!=(k,p.resolve()) and set(src)-set(need) and any(not set(v)<=src.get(f,set()) for f,v in need.items()):raise ValueError('其他来源需核对')
    ops=[r for r in rows(a,'operations') if r.get('type')=='outliers']
    if len(ops)>1:raise ValueError('多种极值方案需核对')
    op=ops[0] if ops else {}
    w=op.get('method','raw')
    if w not in methods(n):raise ValueError('未覆盖的极值方案')
    ref,target=market27.reference(n) if market27.active(n) else gold(n,w,alt)
    x=ref.set_index(keys)
    t=pd.read_csv(p/'evidence.csv',dtype=str,keep_default_na=False)
    if t.empty or t[keys].eq('').any().any():raise ValueError('空明细或空键')
    csvok=set(t)==set(cols+keys)
    for key in ('year','offset'):
        if key in keys:t[key]=t[key].astype(int)
    pts={}
    def add(c,m,frac):
        assert np.isfinite(frac) and 0<=frac<=1
        pts[c]=[m,float(frac*m)]
    add('来源',5,np.mean([len(set(v)&src.get(f,set()))/len(v) for f,v in need.items()]))
    models=rows(a,'models')
    declared=first(a,'models')
    matched=declared.get('estimator')==model
    if n==28 and declared.get('code')==model and declared.get('estimator')=='two_group_two_period_mean_difference':
        matched=True
    if n==25 and len(models)==3:
        specs=[('basic_full','cash~rate+size'),('common_sample','cash~rate+size'),
               ('common_sample','cash~rate+size+volatility')]
        matched=matched or all(m.get('estimator')=='ols' and m.get('sample')==sample
            and ''.join(str(m.get('spec','')).split())==spec for m,(sample,spec) in zip(models,specs))
    add('模型',5,matched)
    alias=matched and declared.get('estimator')!=model
    normalized=[]
    if n not in MARKET:add('身份',3,identity(t,n,a,p))
    t=t.set_index(keys,verify_integrity=True)
    common=len(x.index.intersection(t.index))
    add('成员F1',11 if n in MARKET else 8,2*common/(len(x)+len(t)))
    count=first(a,'samples').get('n')
    add('声明行数',1,type(count) is int and count==len(t))
    add('实际行数',1,len(t)==len(x))
    add('证据登记',2,'evidence.csv' in (a.get('artifacts') or []))
    dw,rw=policy(n)
    z=t.reindex(index=x.index,columns=cols)
    exact={}
    for c in cols:
        if c in ('date','start','end'):
            if n==23 and c in ('start','end') and market27.month_boundaries.get():
                z[c], converted = market27.window_month(z[c])
                if converted:normalized.append(c)
            elif n==23 and c in ('start','end'):
                dt=pd.to_datetime(z[c].where(z[c].str.fullmatch(r'\d{4}-\d{2}-\d{2}',na=False)),format='%Y-%m-%d',errors='coerce')
                mask=dt.dt.is_month_start if c=='start' else dt.dt.is_month_end
                if mask.any():
                    normalized.append(c)
                    z.loc[mask,c]=dt[mask].dt.strftime('%Y-%m')
            q=z[c].eq(x[c]).to_numpy()
        else:
            v=pd.to_numeric(z[c],errors='coerce').to_numpy(dtype=float)
            y=x[c].to_numpy()
            if c!='volatility' and not np.isfinite(v).all():csvok=False
            discrete=c in DISCRETE and not (n==29 and c=='post')
            q=v==y if discrete else np.isclose(v,y,atol=1e-9,rtol=1e-6)
            if c=='volatility':q|=np.isnan(y)&z[c].eq('').to_numpy()
            if c=='weight':q=np.isclose(v,y,atol=1e-6,rtol=1e-5)&(v>=-1e-8)
            if c in ('synthetic','gap','pre','post','ratio') and n in (21,29):q=np.isclose(v,y,atol=1e-7,rtol=1e-5)
        exact[c]=q
        if c in DERIVED and not (c=='post' and n==28):
            rate=np.mean([1 if ok else band(float(i),float(j)) if np.isfinite(i) else 0 for ok,i,j in zip(q,v,y)])
        else:rate=q.mean()
        add('明细.'+c,dw[c],rate)
    if n not in MARKET:
        cc=CONT[n].split()
        before=gold(n,'raw',alt)[0].set_index(keys)
        changed=~np.isclose(x[cc],before[cc],equal_nan=True,rtol=1e-6,atol=1e-9)
        correct=np.column_stack([exact[c] for c in cc])
        def bounds(c):
            b=op.get('bounds',{}).get(c,[])
            return len(b)==2 and np.allclose(b,[x[c].min(),x[c].max()])
        add('缩尾决策',3,w!='raw' and (correct[changed].any() if changed.any() else correct.all() and all(map(bounds,cc))))
        from tail_evidence import record
        record(changed,correct,pts['缩尾决策'][1])
    missing=[f for f in ['analysis.py','requirements.txt','evidence.md','answer.json','evidence.csv'] if not (p/f).is_file()]
    schema=a.get('task_id')==k and a.get('schema_version')=='0.1' and a.get('status')=='completed' and all(isinstance(a.get(c),list) for c in KEYS[3:])
    r=first(a,'results')
    if isinstance(a.get('results'),dict):r=a['results']
    if not r and isinstance(a.get('results'),list) and len(a['results'])==len(fields):
        schema=False;r=dict(zip(fields,a['results']))
    blocks=[('结果.',30,target)] if n in MARKET else [('条件.',20,target),('主口径.',18,gold(n,main(n),alt)[1])]
    for prefix,weight,targets in blocks:
        for c,y in targets.items():
            v=r.get(c)
            if isinstance(v,str) and not isinstance(y,str):
                schema=False
                try:v=json.loads(v)
                except ValueError:pass
            if type(y)==float:
                valid=type(v) in (int,float) and math.isfinite(v)
                frac=band(v,y,c=='within_r2') if valid else 0
                if valid and n==21 and c=='minimum' and -1e-8<=v<=1e-6:frac=1
            else:
                valid=type(v)==type(y)
                frac=valid and y==v
            schema=schema and valid
            add(prefix+c,weight*rw[c]/30,frac)
    fmt=[int(schema and not alias),int(csvok and not normalized),int(not missing)]
    return dict(status='draft',points=pts,notes=dict(model_alias=alias,normalized_months=normalized,method=w,indicator=alt,n=len(t),target=len(x),common=common),
                format_items=fmt,format_score=sum(fmt),missing=missing,pending=[],reproduction='not_run',total=None)
def evaluate(k,p):
    try:return assess(k,Path(p))
    except (OSError,TypeError,KeyError,IndexError,AttributeError,ValueError,OverflowError) as e:
        return dict(status='review',pending=[str(e)],total=None)

