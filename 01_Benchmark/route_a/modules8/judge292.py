"""Offline Course8 2.9.2. Layer over a matching 2.9.1 score, no submitted code runs."""
from pathlib import Path
from copy import deepcopy
import numpy as np
import pandas as pd
import judge291 as old
from judge291 import up, judge26, keymap, load

VERSION='course8-v2.9.2'
UNITS=(.000001,.0001,.001,.01,100,1000,10000,1000000)
LEVELS=('normal','minor','review','confirmed')


def candidates(ref,n,col,method):
    mat=old.candidates()
    idx=ref.index
    if not isinstance(idx,pd.MultiIndex):
        idx=pd.MultiIndex.from_arrays([idx,np.full(len(idx),2023)])
    mat=mat.reindex(idx).set_axis(ref.index).copy()
    for factor in UNITS:
        mat[f'scale*{factor:g}']=ref[col]*factor
    if method!='raw':
        # Do not impute missing histories to estimate quantiles.
        mat=mat.dropna(axis=1)
        if n in (21,29) and method!='year_linear01':
            pre=up.g8.process(mat[mat.index.get_level_values(1)<2022],method)
            mat=mat.clip(pre.min(),pre.max(),axis=1)
        else:
            mat=up.g8.process(mat,method)
    return mat


def groups(idx):
    names=idx.get_level_values(0)
    ans={'firms':int(names.nunique()),'example_firms':list(map(str,names.unique()[:6]))}
    if isinstance(idx,pd.MultiIndex):
        ans['by_year']={str(y):int(c) for y,c in idx.get_level_values(1).value_counts().items()}
    return ans


def diagnose(n,col,observed,raw,expected,method,can_limit):
    y=observed.to_numpy(float)
    target=expected.to_numpy(float)
    valid=np.isfinite(y)&np.isfinite(target)
    diff=valid & ~up.close(y,target)
    count=int(diff.sum())
    detail=dict(level='normal',count=count,compared=int(valid.sum()),method=method)
    if not count:return detail
    detail.update(groups(observed.index[diff]))
    # Require a column-wide rounding signature, not simply a loose tolerance.
    for digits in (6,7,8,9):
        if np.allclose(y[valid],target[valid].round(digits),atol=1e-12,rtol=0):
            return dict(detail,reason='rounding',digits=digits)
    if np.max(np.abs(y[diff]-target[diff]))<=5.01e-7:
        return dict(detail,reason='precision_only')
    detail['level']='minor' if count<3 else 'review'
    detail['reason']='unexplained'
    pool=candidates(raw,n,col,method)
    hits=up.close(pool.to_numpy()[diff],y[diff,None]) & np.isfinite(pool.to_numpy()[diff])
    totals=hits.sum(axis=0)
    leaders=[dict(formula=str(pool.columns[i]),hits=int(totals[i])) for i in np.argsort(-totals)[:4] if totals[i]]
    detail['support']=leaders
    if not leaders:return detail
    if int((totals==count).sum())!=1:
        detail['reason']='mixed_or_ambiguous'
        return detail
    formula=leaders[0]['formula']
    if col in ('roa','pre_roa') and formula in {
            'profit/'+den+'@t-'+('2' if col=='pre_roa' else '0') for den in ('assets','avg_assets')}:
        return dict(detail,reason='permitted_roa_check',level='review')
    detail.update(formula=formula,reason='candidate',fraction=count/int(valid.sum()))
    # Do not extrapolate from sparse evidence or partial winsor boundaries.
    if (can_limit and count>=old.MIN_ROWS and detail['firms']>=old.MIN_FIRMS
            and detail['fraction']>=.05 and len(np.unique(y[diff]))>=5
            and (method=='raw' or count==int(valid.sum()))):
        detail.update(level='confirmed',reason='unique_reconstruction')
    return detail


def limit(b,n,findings):
    limits={}
    for label,(mx,v) in list(b['points'].items()):
        if not label.startswith('执行.') or v<=0:continue
        f=label.split('.',1)[1]
        causes={c:d['fraction'] for c,d in findings.items()
                if d['level']=='confirmed' and old.depends(n,f,c)}
        if not causes:continue
        cap=mx*(1-.5*max(causes.values()))
        if v>cap+1e-10:
            b['points'][label][1]=cap
            limits[f]=dict(before=v,after=cap,inputs=causes)
    loss=sum(z['before']-z['after'] for z in limits.values())
    if loss:
        for key in ('subtotal','before_cap'):
            b[key]=round(b[key]-loss,9)
    return limits


def upgrade(k,folder,baseline):
    if baseline.get('version')!=old.VERSION or baseline.get('task_id')!=k:
        raise ValueError('Expected matching 2.9.1 result')
    b=deepcopy(baseline)
    b['version']=VERSION
    n=int(k[1:])
    if n in judge26.MARKET or b.get('subtotal') is None or not b.get('process'):
        return b
    info=b['process']
    u=info.get('upstream',{})
    prior=info.get('gate291',{})
    findings={}
    audit=info['gate292']=dict(level='normal',columns=findings,limits={},alerts=[])
    for col,v in prior.get('inputs',{}).items():
        if v.get('confirmed'):
            findings[col]=dict(level='confirmed',reason='inherited',fraction=1.,
                               formula=v['alternatives'][0],count=v['rows'])
    todo=set(u.get('reference_mismatch',{}))-set(findings)
    if info.get('scope29',{}).get('verified'):todo.clear()
    if b['notes'].get('method_check',{}).get('verified_rank_rule'):todo.clear()
    if todo:
        p=Path(folder)
        a=load(p/'answer.json')
        t=judge26.table(k,p)
        if n<17:keymap(t,k,a,p,{})
        else:up.identity(t,n,a,p)
        ref,cols=up.base(n,b['notes'])
        sub=t.set_index(ref.index.names,verify_integrity=True)
        method=b['notes']['method']
        expected=up.treated(n,ref[cols].copy(),method)
        idx=sub.index.intersection(ref.index)
        same_members=not any(u.get(c) for c in ('extra','omitted','common_extra','common_omitted'))
        for c in sorted(todo):
            if method!='raw' and not same_members and not u.get('tail',{}).get('mismatches',{}).get(c,1):
                findings[c]=dict(level='normal',reason='member_specific_bounds')
                continue
            obs=sub.loc[idx,c]
            target=expected.loc[idx,c]
            raw=ref.loc[idx,cols]
            auto=(method=='raw' or same_members) and c not in ('recorded','volatility')
            findings[c]=diagnose(n,c,obs,raw,target,method,auto)
            if c=='volatility' and u.get('common_extra') and not findings[c]['count']:
                findings[c]['reason']='common_membership'
    audit['level']=max([v['level'] for v in findings.values()]+['normal'],key=LEVELS.index)
    audit['limits']=limit(b,n,findings)
    audit['alerts']=[c for c,v in findings.items() if v['level'] in ('review','confirmed')]
    # Review status, sample diagnostics and inherited penalties are never erased.
    audit['needs_review']=bool(b['status']=='review' or any(v['level']=='review' for v in findings.values()))
    return b


def score(k,folder,*,legacy_market=False):
    return upgrade(k,folder,old.score(k,folder,legacy_market=legacy_market))

