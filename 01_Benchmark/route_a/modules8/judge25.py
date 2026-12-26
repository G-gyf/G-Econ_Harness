"""v2.5 preserves 19/18. Verify the fraction of required tail replacements."""
import judge24
from tail_evidence import capture

VERSION = 'course8-v2.5'

def score(k, p):
    evidence = {}
    token = capture.set(evidence)
    try:
        b = judge24.score(k, p)
    finally:
        capture.reset(token)
    b['version'] = VERSION
    if b.get('status') != 'draft' or k in judge24.RETURNS:
        return b
    if not evidence:
        raise ValueError('缺少缩尾核验记录')
    count = evidence['expected']
    rate = evidence['matched']/count if count else float(evidence['confirmed'])
    b['notes']['tail_evidence'] = evidence
    pts = b['points']
    pts['缩尾决策'] = [3, 3*rate if evidence['confirmed'] else 0]
    # Keep the old evidence gate for T01 and bounds-only cases.
    b['subtotal'] = min(90, round(sum(v for _,v in pts.values()),9))
    return b

def finalize(b, reproduction):
    if b.get('version') != VERSION:
        raise ValueError('评分版本不匹配')
    result = judge24.finalize(dict(b,version=judge24.VERSION), reproduction)
    return dict(result,version=VERSION)
