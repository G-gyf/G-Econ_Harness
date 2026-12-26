"""Versioned market fixtures. Only the current scoring call can select a variant."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
import json
import pandas as pd
from tasks30 import tasks

ROOT = Path(__file__).resolve().parent
FIELDS = {7: ['Ndaytrd'], 8: [], 15: ['Ndaytrd'], 16: ['Msmvosd'],
          23: ['Ndaytrd'], 24: ['Mnvaltrd'], 30: []}
IDS = {f'T{n:02}' for n in FIELDS}
_active = ContextVar('course8_market_task', default=None)


@contextmanager
def variant(k):
    token = _active.set(k)
    try:
        yield
    finally:
        _active.reset(token)


# Only v2.7.2 and later opt in. Historical score engines retain their own rules.
month_boundaries = ContextVar('course8_month_boundaries', default=False)


def window_month(values):
    """Normalize exact ISO first/last dates only. Leave bad dates and other days unequal."""
    raw = values.astype('string')
    dates = pd.to_datetime(raw.where(raw.str.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',na=False)),
                           format='%Y-%m-%d',errors='coerce')
    mask = dates.dt.is_month_start | dates.dt.is_month_end
    return values.mask(mask, dates.dt.strftime('%Y-%m')), mask.any()


def active(n):
    return _active.get() == f'T{n:02}'


def reference(n):
    if not active(n):
        raise ValueError('题版与参考答案不匹配')
    k = f'T{n:02}'
    folder = ROOT / 'private' / 'market27' / k
    x = pd.read_csv(folder / 'evidence.csv', dtype={'stock': str}, float_precision='round_trip')
    results = json.loads((folder / 'results.json').read_text('utf8'))
    keys, cols, fields = tasks[k][2:5]
    if list(x) != keys + cols or x.duplicated(keys).any() or set(results) != set(fields):
        raise ValueError('收益题参考结构异常')
    return x, {field: results[field] for field in fields}


@lru_cache(maxsize=1)
def first_lag():
    # T08's first forecast requires one observation outside the submitted period.
    from gold16 import market
    m = market()
    grid = m.pivot(index='Stkcd', columns='Trdmnt', values='Mretwd')
    eligible = grid[['2022-09','2022-10','2022-11']].notna().all(axis=1)
    return float(grid.loc[eligible, '2022-12'].mean())
