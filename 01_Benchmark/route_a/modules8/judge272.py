"""Course8 v2.7.2. Score T23 window endpoints by month, keeping format separate."""
import judge271 as previous
import market27

VERSION = 'course8-v2.7.2'
same = previous.same


def score(k, folder, *, legacy_market=False):
    token = market27.month_boundaries.set(k == 'T23')
    try:
        result = previous.score(k, folder, legacy_market=legacy_market)
    finally:
        market27.month_boundaries.reset(token)
    return dict(result, version=VERSION)


def _prior(b):
    if b.get('version') != VERSION:
        raise ValueError('评分版本不匹配')
    return dict(b, version=previous.VERSION)


def resolve(b, folder, action, note):
    return dict(previous.resolve(_prior(b), folder, action, note), version=VERSION)


def finalize(b, reproduction):
    return dict(previous.finalize(_prior(b), reproduction), version=VERSION)
