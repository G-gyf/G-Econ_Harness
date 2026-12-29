"""Offline 2.9.1: observable input substitutions, dependent fields and membership refits."""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import numpy as np
import pandas as pd

import judge29
import judge26
import upstream27 as up
from judge_v2 import load, keymap

VERSION = 'course8-v2.9.1'
# Conservative minimum evidence for a deterministic alternative, not a statistical test.
MIN_ROWS = 30
MIN_FIRMS = 10
KEY_ONLY = set('n firms years singletons lost treated_n control_n loss_n events donors '
               'controls21 controls23 treated_years share21 exposed post_rows valid '
               'n1 n2 n3 parallel_proven exclusion_proven df proven median absorbed'.split())


def depends(n, field, column):
    """Dependencies of result fields on continuous inputs, not on membership."""
    if field in KEY_ONLY:
        return False
    if n == 27 and column in ('zlev','zgrowth'):
        return field.endswith('_'+column[1:])
    if n in (3,11,19,27):
        if field in ('first','first_f','joint_f','partial_r2') or field.startswith(('first_','f_')):
            return column not in ('roa','growth','rate')
        if field == 'ols':
            return column != 'instrument'
        if field.startswith('reduced_'):
            return column != 'lev'
    if n == 21 and field == 'weight_sum':
        return False
    if n == 5 and column == 'roa':
        return field in ('att','counterfactual')
    if n == 9 and field in ('minimum','maximum'):
        return column == 'cash'
    if n == 13:
        if field.startswith('before_'):
            return field == 'before_'+column
        if column == 'growth':
            return field == 'att'
    if n == 22 and field == 'zeros':
        return column == 'recorded'
    if n == 25 and column == 'volatility':
        return field in ('b3','control_change','total_change')
    return True


@lru_cache(None)
def candidates():
    """Raw ratios on verified firm-year identities; lags use calendar years."""
    h = up.g30.panel(False).copy()
    bs = up.statement('FS_Combas', ('A001123000','A001000000'))
    keys = pd.MultiIndex.from_arrays([h.Stkcd,h.index.get_level_values(1)])
    inventory = bs.A001123000.reindex(keys).to_numpy()
    assert np.allclose(bs.A001000000.reindex(keys).to_numpy(),h.assets)
    def lag(s,j=1):
        z = s.copy()
        z.index = pd.MultiIndex.from_arrays([h.index.get_level_values(0),
                                            h.index.get_level_values(1)+j],names=h.index.names)
        return z.reindex(h.index)
    avg = (h.assets+lag(h.assets))/2
    x = {'log_assets':h['size'],'sales_growth':h.sales/lag(h.sales)-1}
    for name,v in [('debt',h.debt),('profit',h.profit),('money',h.money),
                   ('operating_flow',h.flow),('fixed_assets',h.fixed*h.assets),
                   ('inventory',inventory)]:
        for den,s in [('assets',h.assets),('avg_assets',avg),('previous_assets',lag(h.assets)),
                      ('sales',h.sales),('debt',h.debt)]:
            if den != name:
                x[name+'/'+den] = v/s.replace(0,np.nan)
    return pd.DataFrame({f'{label}@t-{j}':lag(v,j) for label,v in x.items() for j in range(4)})


def identify(observed, target, alternatives):
    z = pd.concat([observed,target],axis=1).dropna()
    a,b = z.iloc[:,0],z.iloc[:,1]
    aligned = alternatives.reindex(a.index)
    ref_hits = int(up.close(a,b).sum())
    detail = dict(rows=len(a),reference_hits=ref_hits,alternatives=[],confirmed=False)
    if (ref_hits or len(a)<MIN_ROWS or a.index.get_level_values(0).nunique()<MIN_FIRMS
            or a.nunique()<5 or len(a)!=len(observed)):
        return detail
    good = np.isfinite(aligned.values) & up.close(aligned.values,a.to_numpy()[:,None])
    matches = aligned.columns[good.all(axis=0)].tolist()
    detail.update(alternatives=matches,confirmed=len(matches)==1)
    return detail


def screen(n, sub, ref, cols, info, method):
    u = info['upstream']
    entire = u.get('entire_column_mismatch',[])
    found = {}
    for c in entire:
        # Never infer substitution from a different winsorisation convention alone.
        if method!='raw' or c not in cols:
            found[c] = dict(confirmed=False,reason='manual_method_check')
            continue
        idx = sub.index.intersection(ref.index)
        if not isinstance(idx,pd.MultiIndex):
            idx2 = pd.MultiIndex.from_arrays([idx,np.full(len(idx),2023)])
            alt = candidates().reindex(idx2).set_axis(idx)
        else:
            alt = candidates()
        found[c] = identify(sub.loc[idx,c],ref.loc[idx,c],alt)
        item = found[c]
        if c in ('roa','pre_roa') and item['confirmed']:
            # End and average assets are both permitted; a declaration conflict
            # is not enough to establish that the economic variable is wrong.
            expr = item['alternatives'][0]
            lag = 2 if c=='pre_roa' else 0
            if expr in (f'profit/assets@t-{lag}',f'profit/avg_assets@t-{lag}'):
                item.update(confirmed=False,reason='permitted_roa_definition')
    return found


def sensitivity(n,sub,ref,info):
    """Drop-only counterfactual, preserving submitted values including tail limits."""
    z = sub[sub.index.isin(ref.index)].copy()
    missing = len(ref.index.difference(sub.index))
    detail = dict(rows=len(sub),retained=len(z),omitted=missing,partial=bool(missing),
                  changes={},sign_flips=[])
    if n==25:
        old = z.common.eq(1)
        keep = old & ref.common.reindex(z.index).eq(1)
        z.loc[~keep,'volatility'] = np.nan
        z['common'] = keep.astype(int)
        detail.update(common_before=int(sub.common.sum()),common_after=int(keep.sum()))
        if info['upstream'].get('common_omitted'):
            detail['partial'] = True
    if len(z)==len(sub) and detail.get('common_before')==detail.get('common_after'):
        detail['status'] = 'cannot_restore_missing' if detail['partial'] else 'unchanged'
        return detail
    if n in up.BALANCED and missing:
        detail['status']='incomplete_panel'
        return detail
    est,_ = judge26.calc(n,z.reset_index())
    for field,pair in info['results'].items():
        before,after = pair['rebuilt'],judge26.scalar(est[field])
        if not np.isfinite(after):
            raise ValueError('nonfinite estimate')
        delta = float(after)-float(before)
        detail['changes'][field] = dict(before=before,after=after,delta=delta)
        if (type(before)==float and before*after<0 and
                min(abs(before),abs(after))>judge26.tolerance(n)[1]):
            detail['sign_flips'].append(field)
    detail['status']='refit'
    return detail


def apply_gate(b,n,verified):
    changes={}
    for label,item in b['points'].items():
        if not label.startswith('执行.'):
            continue
        field = label.split('.',1)[1]
        causes = sorted(c for c in verified if depends(n,field,c))
        if causes and item[1]>0:
            old = item[1]
            item[1] = min(old,item[0]/2)
            changes[field]=dict(before=old,after=item[1],inputs=causes)
    loss = sum(v['before']-v['after'] for v in changes.values())
    b['subtotal'] = round(sum(v for _,v in b['points'].values()),9)
    b['before_cap'] = round(b['before_cap']-loss,9)
    return changes


def upgrade(k,folder,baseline):
    if baseline.get('version')!=judge29.VERSION or baseline.get('task_id')!=k:
        raise ValueError('Expected matching v2.9 replay')
    b=deepcopy(baseline)
    b['version']=VERSION
    p=Path(folder)
    n=int(k[1:])
    if n in judge26.MARKET or b.get('subtotal') is None or b.get('status')!='draft':
        return b
    info=b['process']
    u=info['upstream']
    audit=info['gate291']=dict(inputs={},limits={},review=[],sensitivity={'status':'unchanged'})
    if any(info['derived'].values()):
        audit['review'].append('derived_discrepancy')
    sample=any(u.get(f) for f in ('extra','omitted','common_extra','common_omitted','unbalanced_firms'))
    if not sample and not u.get('entire_column_mismatch'):
        return b
    t=judge26.table(k,p)
    a=load(p/'answer.json')
    if n<17:
        keymap(t,k,a,p,{})
    else:
        up.identity(t,n,a,p)
    ref,cols=up.base(n,b['notes'])
    sub=t.set_index(ref.index.names,verify_integrity=True)
    found=screen(n,sub,ref,cols,info,b['notes']['method'])
    audit['inputs']=found
    confirmed=[c for c,v in found.items() if v['confirmed']]
    if len(confirmed)!=len(found):
        audit['review'].append('unresolved_input')
    if confirmed:
        audit['limits']=apply_gate(b,n,confirmed)
        audit['review'].append('confirmed_substitution')
    if sample:
        try:
            s=sensitivity(n,sub,ref,info)
        except (ValueError,KeyError,ArithmeticError,AssertionError,np.linalg.LinAlgError) as exc:
            s=dict(status='unavailable',error=str(exc)[:150])
        audit['sensitivity']=s
        if s['status']!='refit' or s.get('partial') or s.get('sign_flips'):
            audit['review'].append('sample_sensitivity')
    return b


def score(k,folder,*,legacy_market=False):
    return upgrade(k,folder,judge29.score(k,folder,legacy_market=legacy_market))

