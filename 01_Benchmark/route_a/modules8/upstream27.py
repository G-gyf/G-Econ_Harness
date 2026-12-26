"""Separate official membership from preprocessing on the submitted observations."""
from functools import lru_cache
import numpy as np
import pandas as pd
import gold_v2 as g8
import gold16 as g16
import gold30 as g30
from judge_v2 import keymap, rows
from judge30 import identity
from reference import process

BALANCED = {4: 2019, 12: 2018, 20: 2018, 21: 2016, 28: 2018, 29: 2016}


def base(n, notes):
    if n < 7:
        x = g8.inputs(f'T{n:02}', notes['definition'], True, *notes['source'])
        return x, [c for c in x if c not in ('treated','post','loss')]
    if n < 15:
        return g16.base(n), g16.COLS[n].split()
    return g30.base(n, 'raw', notes['indicator']), g30.CONT[n].split()


@lru_cache(None)
def statement(name, fields):
    data = pd.read_excel(g8.DATA / (name + '.xlsx'), dtype=str,
                         usecols=['Stkcd','Accper','Typrep',*fields])
    x = data[data.Typrep.eq('A') & data.Accper.str.endswith('-12-31', na=False)].copy()
    x['year'] = x.Accper.str[:4].astype(int)
    return x.set_index(['Stkcd','year'], verify_integrity=True)[list(fields)].astype(float)


def extra_values(n, notes, raw, ids, stock):
    # Only reconstruct values for the tail check. Never admit extra rows to the gold sample.
    panel = g30.panel(False).reset_index()
    codes = panel.groupby('firm_id').Stkcd.agg(lambda s: s.iloc[0] if s.nunique()==1 else None)
    def compute(code, year, col):
        def value(book, fields, field, lag):
            return statement(book, fields)[field].get((code, year-lag), np.nan)
        def assets(j):
            return value('FS_Combas', ('A001000000','A002000000','A001101000','A001212000'), 'A001000000', j)
        def ratio(field, j):
            return value('FS_Combas', ('A001000000','A002000000','A001101000','A001212000'), field, j)/assets(j)
        def cash(j): return ratio('A001101000', j)
        def rate(j): return value('FS_Comscfd', ('C001000000',), 'C001000000', j)/assets(j)
        def sales(j): return value('FS_Comins', ('B001101000','B002000000'), 'B001101000', j)
        def growth(j): return sales(j)/sales(j+1)-1
        def size(j): return np.log(assets(j))
        fi, lf = notes.get('source', (False, notes.get('indicator', False)))
        if col in ('roa','pre_roa'):
            j = 2 if col=='pre_roa' else 0
            avg = notes['definition']=='average'
            if fi:
                f = 'F050203B' if avg else 'F050201B'
                return value('FI_T5', (f,), f, j)
            denom = (assets(j)+assets(j+1))/2 if avg else assets(j)
            return value('FS_Comins', ('B001101000','B002000000'), 'B002000000', j)/denom
        if col in ('lev','instrument','zlev'):
            j = 2 if col!='lev' else 1
            if lf: return value('FI_T1', ('F011201A',), 'F011201A', j)
            return ratio('A002000000', j)
        if col=='size': return size(2 if n in (5,13) else 1)
        if col=='growth': return growth(0)
        if col=='zgrowth': return growth(2)
        if col=='cash': return cash(2 if n==13 else int(n in (9,11,14,19)))
        if col in ('z2','iv','z3'): return cash(3 if col=='z3' else 2)
        if col=='flow': return rate(2)
        if col=='rate': return rate(int(n!=27))
        if col=='fixed': return ratio('A001212000', 1)
        if col=='recorded': return max(rate(0),0)
        if col=='volatility': return np.std([growth(j) for j in (1,2,3)], ddof=1)
        fn = {'dcash':cash,'dflow':rate,'dsize':size}[col]
        return fn(0)-fn(1)
    for pos in ids:
        key = raw.index[pos]
        firm, year = key if isinstance(key,tuple) else (key,2023)
        code = stock.iloc[pos] if stock is not None else codes.get(firm)
        if not code: continue
        for c in raw:
            raw.iat[pos,raw.columns.get_loc(c)] = compute(code,year,c)


def treated(n, raw, method):
    if n < 17:
        return process(raw, method)
    return g30.preprocess(n, raw.copy(), method)


def close(x, y):
    return np.isclose(x, y, rtol=1e-6, atol=1e-9, equal_nan=True)


def check(n, t, a, folder, notes, *, inspect_methods=False):
    ref, cols = base(n, notes)
    z = t.copy()
    mode = a.get('entity_key',{}).get('type','auto')
    if n < 17:
        meta = {}
        keymap(z, f'T{n:02}', a, folder, meta)
        mode = meta['mode']
        identity_rate = meta['identity'][-1]
    else:
        identity_rate = identity(z, n, a, folder)
        if mode=='auto':
            mode = 'stock_code' if t.firm_id.isin(g30.panel(False).Stkcd).any() else 'company_id'
    sub = z.set_index(ref.index.names)
    if not sub.index.is_unique: raise ValueError('身份映射后主键重复')
    included = sub.index.isin(ref.index)
    detail = dict(extra=int((~included).sum()), omitted=int((~ref.index.isin(sub.index)).sum()),
                  identity_rate=float(identity_rate), method=notes['method'])
    if n in BALANCED:
        years = set(range(BALANCED[n], 2021 if n==4 else 2026))
        detail['unbalanced_firms'] = sum(set(g.year)!=years for _,g in t.groupby('firm_id'))
    if n==25:
        common = sub.index[sub.common.eq(1)]
        expected = ref.index[ref.common.eq(1)]
        detail.update(common_extra=len(common.difference(expected)),common_omitted=len(expected.difference(common)))
    method = notes['method']
    expected = treated(n, ref[cols], method)
    actual = sub.loc[included,cols]
    target = expected.reindex(actual.index)
    bad = {c:int((~close(actual[c],target[c])).sum()) for c in cols}
    detail['reference_mismatch'] = {c:i for c,i in bad.items() if i}
    detail['entire_column_mismatch'] = [c for c,i in bad.items() if i and i==len(actual)]
    if method=='raw' and not inspect_methods: return detail
    raw = ref[cols].reindex(sub.index)
    if n==1:
        raw = sub[['before_'+c for c in cols]].copy()
        raw.columns = cols
        if inspect_methods and (not included.all() or not close(raw,ref[cols].reindex(raw.index)).all()):
            detail['unverified']='缩尾前明细不能从原表完整确认'
            return detail
    elif not included.all():
        extra_values(n, notes, raw, np.flatnonzero(~included), t.firm_id if mode=='stock_code' else None)
    if n==25:
        raw.loc[sub.common.eq(0),'volatility'] = np.nan
    missing = ~np.isfinite(raw)
    if n==25: missing.loc[sub.common.eq(0),'volatility'] = False
    if missing.any().any():
        detail['unverified'] = '所交成员的原始变量无法完整重建'
        return detail
    op = next((op for op in rows(a,'operations') if op.get('type')=='outliers'), {})
    declared = set(op.get('columns',[]))
    observed = sub[cols]
    if inspect_methods:
        # Check all eligible branches against the actual members, never against scores.
        detail['columns']=list(cols)
        detail['matches']=[w for w in g8.METHOD if not (w=='year_linear01' and n in (5,13))
                           and close(observed,treated(n,raw,w)).all()]
        detail['rank_variant']=False
        if method=='order01' and not detail['matches'] and not raw.isna().any().any():
            ordered=np.sort(raw.to_numpy(),axis=0)
            lo=int(np.ceil(.01*len(raw)))-1
            hi=int(np.floor(.99*len(raw)))-1
            if hi>lo:
                detail['rank_variant']=bool(close(observed,np.clip(raw.to_numpy(),ordered[lo],ordered[hi])).all())
        return detail
    after = treated(n,raw,method)
    changed = ~close(raw,after)
    agree = close(observed,after)
    matched = changed & agree & np.array([c in declared for c in cols])
    count = int(changed.sum())
    if count:
        confirmed = bool(matched.any())
        if n==1:
            delta = (after-raw).to_numpy()
            confirmed = all((matched[:,j] & (delta[:,j]*s>0)).any() for j in range(len(cols)) for s in (-1,1))
    else:
        bounds = op.get('bounds',{})
        confirmed = bool(agree.all() and declared==set(cols) and all(
            len(bounds.get(c,[]))==2 and close(bounds[c],[after[c].min(),after[c].max()]).all() for c in cols))
    detail['tail'] = dict(expected=count, matched=int(matched.sum()), confirmed=confirmed,
                          missing_columns=sorted(set(cols)-declared),
                          mismatches={c:int((~agree[:,j]).sum()) for j,c in enumerate(cols)})
    if not agree.all():
        detail['consistent_alternatives'] = [w for w in g8.METHOD if w!=method
            and not (w=='year_linear01' and n in (5,13)) and close(observed,treated(n,raw,w)).all()]
    return detail
