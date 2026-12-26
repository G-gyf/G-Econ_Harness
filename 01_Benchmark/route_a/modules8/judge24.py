"""Course8 19/18. Keep raw components until independent reproduction is checked."""
import json
import sys
from judge22 import score as evaluate22
from tasks30 import NEW, MARKET
from judge30 import evaluate as evaluate30

VERSION = 'course8-v2.4'
REGULAR = {'T02','T03','T04','T05','T06','T09','T10','T11','T12','T13','T14'}
MONTHLY = {'T07','T08','T15','T16'}
REGULAR.update(k for k in NEW if int(k[1:]) not in MARKET)
RETURNS = MONTHLY | {f'T{n}' for n in MARKET}


def score(k, p):
    if k not in REGULAR | RETURNS | {'T01'}:
        raise ValueError('未配置本题评分权重')
    b = evaluate30(k, p) if k in NEW else evaluate22(k, p)
    b.update(version=VERSION, total=None)
    if b.get('status') != 'draft':
        if k in NEW:return b
        # A partial v2.2 evaluation cannot be converted to a B score.
        b['unconverted_v22'] = {key:b.pop(key) for key in
                                ('points','subtotal','maximum') if key in b}
        return b
    pts = b['points']
    notes = b['notes']
    if k not in NEW and k not in MONTHLY:
        notes['v22_delta'] = notes.pop('delta')
        notes['v22_subtotal'] = b['subtotal']
    if k not in RETURNS:
        scale = 21 / 37 if k == 'T01' else 1
        for prefix, weight in [('条件.',19), ('主口径.',18)]:
            keys = [key for key in pts if key.startswith(prefix)]
            base = sum(pts[key][0] for key in keys)
            factor = weight * scale / base
            for key in keys:
                pts[key] = [v * factor for v in pts[key]]
    maximum = 90
    if abs(sum(w for w, _ in pts.values()) - maximum) > 1e-6:
        raise ValueError('分项权重合计异常')
    subtotal = round(sum(s for _, s in pts.values()), 9)
    if not 0 <= subtotal <= maximum + 1e-6:
        raise ValueError('客观分超出范围')
    # v2.2 rounds individual thirds to eight decimals.
    b.update(maximum=maximum, raw_maximum=maximum+10, subtotal=min(maximum,subtotal))
    return b


def finalize(b, reproduction):
    """Apply verified execution, table and result credits once, per question."""
    if b.get('version') != VERSION or b.get('status') != 'draft':
        raise ValueError('仅可结算 v2.4 已判定答卷')
    if not isinstance(reproduction,(list,tuple)) or len(reproduction)!=3 or any(
        type(x) is not int or x not in (0,w) for x,w in zip(reproduction,(1,3,3))
    ) or (not reproduction[0] and any(reproduction[1:])):
        raise ValueError('复现分应为运行、明细和结果三项已核分值')
    raw = b['subtotal'] + b['format_score'] + sum(reproduction)
    return dict(b, reproduction=list(reproduction), raw_total=raw,
                total=round(raw * 100 / b['raw_maximum'], 8))


if __name__ == '__main__':
    print(json.dumps(score(*sys.argv[1:]),ensure_ascii=False,indent=2))
