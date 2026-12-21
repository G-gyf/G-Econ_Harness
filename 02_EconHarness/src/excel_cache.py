"""Cache decoded worksheet rows before pandas interprets headers, dtypes or NA."""
import datetime as dt
import hashlib
import json
import time
from pathlib import Path


def encode(value):
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return {type(value).__name__: value.isoformat()}
    if isinstance(value, dt.timedelta):
        return {'delta': [value.days, value.seconds, value.microseconds]}
    raise TypeError(type(value).__name__)


def decode(obj):
    if 'delta' in obj:
        return dt.timedelta(*obj['delta'])
    for name in ('datetime', 'date', 'time'):
        if name in obj:
            return getattr(dt, name).fromisoformat(obj[name])
    raise ValueError('invalid cell')


def fast_dimensions():
    """Avoid an end-event scan for missing dimensions in read-only worksheets."""
    from openpyxl.worksheet._reader import WorkSheetParser, DATA_TAG, DIMENSION_TAG, iterparse
    from openpyxl.worksheet.dimensions import SheetDimension

    def dimensions(parser):
        # OOXML declares dimensions before sheetData. Stop at its opening tag.
        for event, node in iterparse(parser.source, events=('start','end')):
            if event == 'start' and node.tag == DATA_TAG:
                return None
            if event == 'end':
                if node.tag == DIMENSION_TAG:
                    return SheetDimension.from_tree(node).boundaries
                node.clear()
        return None
    WorkSheetParser.parse_dimensions = dimensions


def install(trial, metrics):
    import pandas as pd
    from pandas.io.excel._openpyxl import OpenpyxlReader
    import inspect
    metrics_fields = tuple(inspect.signature(OpenpyxlReader.get_sheet_data).parameters)
    if pd.__version__ not in ('2.0.3','2.3.3') or metrics_fields != ('self','sheet','file_rows_needed'):
        return
    try:
        if any((trial/"data").rglob("*.xlsx")):
            fast_dimensions()
    except (ImportError, AttributeError):
        pass
    original = OpenpyxlReader.get_sheet_data

    def rows(reader, sheet, file_rows_needed=None):
        t = time.perf_counter()
        path = getattr(reader.handles.handle, 'name', None)
        if not reader.book.read_only or not reader.book.data_only:
            return original(reader, sheet, file_rows_needed)
        if not isinstance(path, str) or not Path(path).resolve().is_relative_to(trial/'data'):
            return original(reader, sheet, file_rows_needed)
        with open(path, 'rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest() if hasattr(hashlib,'file_digest') else hashlib.sha256(stream.read()).hexdigest()
        key = hashlib.sha256(json.dumps([pd.__version__, digest, sheet.title, file_rows_needed]).encode()).hexdigest()
        name = key+'.rows'
        hit = False
        for src in (trial.parent/'excel_cache'/name, trial/'tmp'/name):
            try:
                raw = src.read_bytes()
                if hashlib.sha256(raw[64:]).hexdigest().encode() == raw[:64]:
                    data = json.loads(raw[64:], object_hook=decode)
                    hit = True
                    break
            except (OSError, ValueError, TypeError):
                pass
        if not hit:
            data = original(reader, sheet, file_rows_needed)
        elapsed = time.perf_counter()-t
        metrics.append(dict(file=Path(path).name, key=key, hit=hit, rows=len(data), read_s=elapsed))
        if not hit:
            try:
                start = time.perf_counter()
                raw = json.dumps(data, ensure_ascii=False, default=encode).encode()
                (trial/'tmp'/name).write_bytes(hashlib.sha256(raw).hexdigest().encode()+raw)
                metrics[-1]['store_s'] = time.perf_counter()-start
            except (TypeError, OSError, ValueError):
                pass
        return data
    OpenpyxlReader.get_sheet_data = rows
