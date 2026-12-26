"""Course8 v2.6: 25/12 and a field-wise ceiling using the submitted table."""
import market27
import json, math, shutil, tempfile, hashlib
from pathlib import Path
from copy import deepcopy
import numpy as np
import pandas as pd
import judge25
from refit26 import tasks, calc, source, MARKET, process
from judge_v2 import load

VERSION='course8-v2.6'
TEXT={'firm_id','stock','match_id','month','start','end','date'}
PREFIX={'主口径':12/18,'条件':25/19,'结果':1}
def scalar(x):
    return x.item() if isinstance(x,np.generic) else x

def result_object(a,k):
    res=a.get('results')
    if isinstance(res,dict):return res
    if isinstance(res,list) and res and isinstance(res[0],dict):return res[0]
    if isinstance(res,list) and len(res)==len(tasks[k][4]):
        return dict(zip(tasks[k][4],res))
    raise ValueError('结果结构无法复算')

def reweight(b):
    groups={}
    for label,(mx,v) in b['points'].items():
        prefix,_,field=label.partition('.')
        if prefix in PREFIX:
            ratio=PREFIX[prefix]
            b['points'][label]=[mx*ratio,v*ratio]
            groups.setdefault(field,[]).append(label)
    if not groups or abs(sum(x[0] for x in b['points'].values())-90)>1e-6:
        raise ValueError('结果字段或分值异常')
    return groups

def table(k,p):
    t=pd.read_csv(p/('panel.csv' if k=='T01' else 'evidence.csv'),dtype=str,keep_default_na=False)
    for c in t:
        if c not in TEXT:
            t[c]=pd.to_numeric(t[c].replace('',np.nan))
            if np.isinf(t[c]).any() or (c!='volatility' and t[c].isna().any()):
                raise ValueError('缺少有限数值 '+c)
    keys=['firm_id','year'] if k=='T01' else tasks[k][2]
    if t.empty or t.duplicated(keys).any():raise ValueError('主键重复或明细为空')
    return t.sort_values(keys).reset_index(drop=True)

def tolerance(n):
    # Extra numerical latitude only for iterative fits. Never apply to estimates of counts.
    return {13:(1e-6,1e-6),21:(1e-5,5e-7),22:(1e-5,1e-7),29:(1e-5,5e-7)}.get(n,(1e-6,1e-9))

def same(v,y,n):
    if isinstance(y,(int,bool)):return type(v)==type(y) and v==y
    if type(v) not in (float,int) or not math.isfinite(v):return False
    r,a=tolerance(n)
    return abs(v-y)<=a+r*abs(y)

def discrepancy(x,y,n):
    x=np.asarray(x);y=np.asarray(y)
    if y.dtype.kind in 'biuOSU':return int((x!=y).sum())
    r,a=tolerance(n)
    return int((~np.isclose(x,y,rtol=r,atol=a,equal_nan=True)).sum())

def market_check(n,t,reported):
    x,v=market27.reference(n) if market27.active(n) else source(n)
    keys=tasks[f'T{n:02}'][2]
    s=t.set_index(keys);g=x.set_index(keys)
    common=s.index.intersection(g.index)
    bad={}
    for c in g:
        values=s.loc[common,c]
        if c in ('start','end'):
            values=market27.window_month(values)[0] if n==23 and market27.month_boundaries.get() else values.str[:7]
        count=discrepancy(values,g.loc[common,c],n)
        if count:bad[c]=count
    return dict(extra=len(s.index.difference(g.index)),omitted=len(g.index.difference(s.index)),
                columns=bad,results=[f for f,y in v.items() if not same(reported.get(f),scalar(y),n)])

def score_copy(k,p,a):
    # Only data are copied. No user Python is imported or executed.
    with tempfile.TemporaryDirectory(prefix='c8-score-') as tmp:
        d=Path(tmp)
        for name in ['panel.csv','unmatched.csv','entity_map.csv','evidence.csv']:
            if (p/name).is_file():shutil.copyfile(p/name,d/name)
        for name in ['analysis.py','requirements.txt','evidence.md']:
            if (p/name).is_file():(d/name).touch()
        (d/'answer.json').write_text(json.dumps(a,allow_nan=False,ensure_ascii=False),'utf8')
        b=judge25.score(k,d)
        if b.get('status')!='draft':raise ValueError('复算副本待核')
        reweight(b)
        return b['points']

def inspect(k,p,b,groups):
    n=int(k[1:])
    t=table(k,p)
    a=load(p/'answer.json')
    reported=result_object(a,k)
    estimates,derived=calc(n,t)
    if n==1:
        z=t[['before_roa','before_lev','before_size']].copy()
        z.columns=['roa','lev','size']
        z.index=pd.MultiIndex.from_frame(t[['firm_id','year']])
        after=process(z,b['notes']['method'])
        columns=next((o.get('columns',[]) for o in a.get('operations',[]) if isinstance(o,dict) and o.get('type')=='outliers'),[])
        for c in z:derived[c]=(after if c in columns else z)[c].values
    results={};diff=[];judgments=[];numeric=[]
    for f in groups:
        y=scalar(estimates[f]);v=reported.get(f)
        if not isinstance(y,(int,float)) or not math.isfinite(y):raise ValueError('估计值无效 '+f)
        results[f]=dict(reported=v,rebuilt=y)
        if not same(v,y,n):
            (judgments if isinstance(y,bool) else diff).append(f)
        elif type(y)==float and not np.isclose(v,y,rtol=1e-6,atol=1e-9):numeric.append(f)
    cols={c:discrepancy(t[c],y,n) for c,y in derived.items()}
    info=dict(rows=len(t),results=results,disagree=diff,judgments=judgments,numeric=numeric,
              derived=cols,caps={},tolerance=tolerance(n))
    if n in MARKET:info['source']=market_check(n,t,reported)
    if diff:
        copy=deepcopy(a)
        new=dict(reported)
        for f in diff:new[f]=results[f]['rebuilt']
        copy['results']=[new]
        alt=score_copy(k,p,copy)
        for f in diff:
            labels=groups[f]
            valid=sum(alt[c][1] for c in labels)
            given=sum(b['points'][c][1] for c in labels)
            if given-valid>1e-6:
                info['caps'][f]=dict(before=given,after=valid)
                info['caps'][f]['original_points']={c:b['points'][c][1] for c in labels}
                for c in labels:b['points'][c][1]*=valid/given
    return info

def score(k,p):
    p=Path(p)
    b=judge25.score(k,p)
    b['version']=VERSION
    b['task_id']=k
    if b.get('status')!='draft':return b
    groups=reweight(b)
    b['before_cap']=round(sum(v for _,v in b['points'].values()),9)
    try:
        info=inspect(k,p,b,groups)
    except (ValueError,KeyError,IndexError,TypeError,ArithmeticError,AssertionError,RuntimeError,np.linalg.LinAlgError) as e:
        b.update(status='review',subtotal=None,process=dict(error=type(e).__name__+' '+str(e)[:160]))
        b.setdefault('pending',[]).append('无法可靠复算，请核对明细与模型')
        return b
    b['process']=info
    b['subtotal']=min(90,round(sum(v for _,v in b['points'].values()),9))
    pending=b.setdefault('pending',[])
    if info['disagree']:pending.append('明细复算差异 '+','.join(info['disagree']))
    if info['judgments']:pending.append('结论判断 '+','.join(info['judgments']))
    mismatch=[c for c,v in info['derived'].items() if v]
    if mismatch:pending.append('派生列不符 '+','.join(mismatch))
    if 'source' in info and any(info['source'].values()):pending.append('收益题原始数据对照不符')
    tail=b.get('notes',{}).get('tail_evidence',{})
    if b.get('notes',{}).get('method') not in (None,'raw') and tail.get('expected',0)>tail.get('matched',0):
        pending.append('缩尾证据不完整，请核对样本、方法及列范围')
    if pending:
        b['status']='review'
        info['submission_hash']=submission_hash(p)
    return b

def finalize(b,reproduction):
    if b.get('version')!=VERSION or b.get('pending') or not b.get('process') or b['process'].get('error'):
        raise ValueError('需通过 v2.6 过程核验并完成复核')
    result=judge25.finalize(dict(b,version=judge25.VERSION),reproduction)
    return dict(result,version=VERSION)


def submission_hash(folder):
    folder=Path(folder)
    h=hashlib.sha256()
    for p in sorted(folder.rglob('*')):
        if p.is_symlink() or not p.resolve().is_relative_to(folder.resolve()):
            raise ValueError('答卷中不允许外部链接')
        if p.is_file():
            h.update(p.relative_to(folder).as_posix().encode('utf8')+b'\0')
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()

def resolve(b,folder,action,note):
    info=b.get('process',{})
    if (b.get('version')!=VERSION or b.get('status')!='review' or b.get('subtotal') is None
            or not info.get('submission_hash') or info.get('error') or not b.get('pending')):
        raise ValueError('仅可处理已成功复算的过程待核卷')
    if info['submission_hash']!=submission_hash(folder):
        raise ValueError('答卷已变化，须重新评分')
    if action not in ('accept','waive') or not note.strip():
        raise ValueError('请指定复核决定并记录依据')
    z=deepcopy(b)
    if action=='waive':
        if not info['caps']:raise ValueError('本题无上限扣分可撤销')
        for cap in info['caps'].values():
            for c,v in cap['original_points'].items():z['points'][c][1]=v
        z['subtotal']=min(90,z['before_cap'])
    z['review_decision']=dict(action=action,reason=note.strip(),pending=b['pending'])
    z.update(pending=[],status='draft')
    return z
