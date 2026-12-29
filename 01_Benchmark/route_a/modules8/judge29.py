"""Offline Course8 2.9. No execution of submitted Python, no writes to submissions."""
from copy import deepcopy
from pathlib import Path
import math

import judge28
import judge26
import upstream27
from judge_v2 import load, rows

VERSION = 'course8-v2.9'
PARTIAL = '仅部分尾部吻合，无法唯一确认实际方法'


def verify_scope(k, folder, result):
    # T01 supplies both before and after columns. Other tasks retain upstream27.
    if k != 'T01':
        return
    info = result['process']
    u = info.get('upstream', {})
    a = load(folder/'answer.json')
    ops = [v for v in rows(a, 'operations') if v.get('type') == 'outliers']
    if len(ops) != 1 or ops[0].get('method') in (None, 'raw'):
        return
    cols = ops[0].get('columns')
    names = {'roa', 'lev', 'size'}
    if not isinstance(cols, list) or not all(isinstance(c,str) for c in cols):
        return
    if not set(cols) < names or not cols or len(set(cols)) != len(cols):
        return
    if (u.get('extra') != 0 or u.get('omitted') != 0 or
            ops[0]['method'] != result['notes']['method'] or
            set(info['derived']) != names or any(info['derived'].values())):
        return
    t = judge26.table(k, folder)
    check = upstream27.check(1,t,a,folder,result['notes'],inspect_methods=True)
    if check.get('unverified') or check['identity_rate'] != 1:
        return
    # Verify each cell, including unchanged central values and excluded columns.
    raw = t[['before_roa','before_lev','before_size']].copy()
    raw.columns = ['roa','lev','size']
    raw.index = t.set_index(['firm_id','year']).index
    expected = judge26.process(raw.copy(),ops[0]['method'])
    changed = {}
    for c in raw:
        target = expected[c] if c in cols else raw[c]
        if not upstream27.close(t[c].to_numpy(),target.to_numpy()).all():
            return
        changed[c] = int((~upstream27.close(raw[c],target)).sum())
        if c in cols and not changed[c]:
            return
    info['scope29'] = dict(columns=cols, changed=changed, verified=True)
    pts = result['points']
    pts['缩尾决策'][1] = 3*len(cols)/len(names)
    if all(f not in info['disagree'] for f in ('beta','se','r2')):
        pts['结果一致'][1] = pts['结果一致'][0]
    if PARTIAL in result['pending']:
        result['pending'].remove(PARTIAL)
        if not result['pending'] and not result.get('missing'):
            result['status'] = 'draft'
    result['diagnostics'] = [v for v in result['diagnostics']
                             if v != '按所交成员核验，缩尾声明与明细未完全吻合']
    result['diagnostics'].append('声明范围内逐值核验通过，未声明列保持原值')


def upgrade(k, folder, baseline):
    if baseline.get('version') != judge28.VERSION or baseline.get('task_id') != k:
        raise ValueError('Expected matching v2.8 replay')
    b = deepcopy(baseline)
    b['version'] = VERSION
    if b.get('subtotal') is None or b.get('missing') or not b.get('process'):
        return b
    n = int(k[1:])
    if n in judge26.MARKET:
        return b
    verify_scope(k,Path(folder),b)
    pts, info = b['points'], b['process']
    fields = [l.split('.',1)[1] for l in pts if l.startswith('条件.')]
    scale = 21/37 if n == 1 else 1
    if not math.isclose(sum(pts['条件.'+f][0] for f in fields),25*scale):
        raise ValueError('Unexpected conditional weight')
    # The legacy conditional reference already corrects membership and source
    # while retaining the recognized method. Keep its capped field-level bands.
    failed = set(info['disagree']) | set(info['judgments'])
    for f in fields:
        key = '条件.'+f
        maximum, given = pts[key]
        pair = info['results'][f]
        ok = f not in failed and judge26.same(pair['reported'],pair['rebuilt'],n)
        pts['执行.'+f] = [maximum*12/25, maximum*12/25 if ok else 0]
        pts[key] = [maximum*13/25, given*13/25]
        if info.get('scope29') and ok:
            # All official members and raw cells verified, same method/column scope.
            pts[key][1] = pts[key][0]
    if not math.isclose(sum(m for m,v in pts.values()),90,abs_tol=1e-6):
        raise ValueError('Invalid total weight')
    if not all(-1e-7 <= v <= m+1e-7 for m,v in pts.values()):
        raise ValueError('Invalid component')
    total = sum(v for m,v in pts.values())
    restored = 0
    for cap in info['caps'].values():
        for key, old in cap['original_points'].items():
            restored += (old-baseline['points'][key][1])*(13/25 if key.startswith('条件.') else 1)
    b.update(subtotal=round(min(90,total),9),before_cap=round(min(90,total+restored),9))
    return b


def score(k, folder, *, legacy_market=False):
    return upgrade(k,folder,judge28.score(k,folder,legacy_market=legacy_market))

