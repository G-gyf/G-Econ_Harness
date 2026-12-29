"""Shared table reader, physical row layout and bounded field inference."""
from dataclasses import dataclass
import re
import threading
from functools import lru_cache
from pathlib import Path

FORMATS={'.csv','.tsv','.xlsx','.parquet'}
UNITS=re.compile(r'没有单位|无单位|无量纲|人民币元|万元|元|元/股|千元|百万元|亿元|股|份|人|%|％|倍|个|天|年|月|次|家|股数|比率|单位[:：].+')
ID=re.compile(r'^(?:stkcd|stkid|ticker|symbol|(?:stock|firm|company|security|employee|fund|industry|city|prov|country|person|region|asset|user|order|customer|entity|bank|group|id)?(?:code|id)|isin|cusip|permno|gvkey|sic|cik|no|index|serial|rowid|编号|序号)$|(?:代码|编码|编号|识别码|标识符|账号|证件号|证券代号)$',re.I)
DATE=re.compile(r'^(?:accper|trdmnt|trddt|annodt|opndt|clsdt|date|time|year|quarter|month|day|period|fyear|统计截止日期|年份|年度|会计期间|季度|月份|日期)$|日期$|时间$|(?:date|year|month)$',re.I)
CAT=re.compile(r'^(?:source|type|markettype|category|industry|gender|dummy|status|flag|group|sex|行业|类别|性别|来源|公告来源|分组)$|类型$|类别$|来源$',re.I)
def text(v):
    import pandas as pd
    return '' if pd.isna(v) else str(v).strip()

def _detect(raw):
    if len(raw)<2:return 2
    code,labels=([text(x) for x in raw.iloc[i]] for i in [0,1])
    pairs=[(c,l) for c,l in zip(code,labels) if c and l]
    chinese=sum(bool(re.fullmatch(r'[a-zA-Z][\w.]*',c) and re.search('[一-鿿]',l)) for c,l in pairs)
    if not pairs or chinese<max(1,len(pairs)*.6):return 2
    anchors=sum(bool(re.fullmatch(r'stkcd|accper|shortname|trdmnt|trddt|markettype|mretwd|[a-z]\d{5,}[a-z]?',c,re.I)) for c,l in pairs)
    if len(raw)>2:
        units=[text(v) for v in raw.iloc[2] if text(v)]
        count=sum(bool(UNITS.fullmatch(x)) for x in units)
        if units and (count>=len(units)*.6 or ('没有单位' in units and anchors>=2)):
            if anchors or '没有单位' in units or count>=2:return 4
    if anchors>=2 and len(raw)>2 and any(re.fullmatch(r'[+-]?\d+(?:\.\d+)?',text(v)) for v in raw.iloc[2]):return 3
    return 2

def _kind(k,label,series):
    import pandas as pd
    names=[re.sub(r'[\s_.-]','',x) for x in (k,label) if x]
    if any(ID.search(n) or re.search(r'[_\s-](?:id|code)$',n,re.I) for n in [k,*names]):return '代码'
    if any(DATE.search(n) for n in names):return '日期'
    if any(CAT.search(n) for n in names):return '分类'
    vals=series.dropna().astype(str).str.strip()
    vals=vals[vals.ne('')]
    if vals.empty:return '未知'
    if vals.str.fullmatch(r'(?:19|20)\d\d[-/年]\d{1,2}(?:[-/月]\d{1,2}日?)?(?:[ T].*)?').mean()>=.9:return '日期'
    if vals.str.fullmatch(r'0\d{2,}').mean()>.75:return '代码'
    ratio=pd.to_numeric(vals,errors='coerce').notna().mean()
    if ratio==1:return '数值'
    return '混合' if ratio else '文本'

def _names(row):
    seen=set()
    result=[]
    for i,v in enumerate(row,1):
        base=text(v) or f'未命名列{i}'
        name=base
        j=2
        while name in seen:
            name=f'{base}.{j}'
            j+=1
        result.append(name)
        seen.add(name)
    return result

def _read(path,sheet,limit,encoding="utf-8-sig"):
    import pandas as pd
    ext=path.suffix.lower()
    if type(sheet) not in (str,int) or (type(sheet) is int and sheet<0) or (ext!='.xlsx' and sheet!=0):
        raise ValueError('invalid sheet')
    options=dict(header=None,dtype='string',keep_default_na=False,na_values=[''],nrows=limit)
    if ext=='.xlsx':
        with pd.ExcelFile(path) as book:
            return book.parse(sheet_name=sheet,**options),book.sheet_names
    if ext in ('.csv','.tsv','.txt'):
        for enc in dict.fromkeys([encoding,'gb18030'] if encoding=='utf-8-sig' else [encoding]):
            try:return pd.read_csv(path,encoding=enc,sep=',' if ext=='.csv' else '\t',skip_blank_lines=False,**options),[]
            except UnicodeError:
                if enc!='utf-8-sig':raise
    if ext=='.parquet':
        if limit is None:return pd.read_parquet(path),[]
        import pyarrow.parquet as pq
        f=pq.ParquetFile(path)
        batch=next(f.iter_batches(batch_size=limit),None)
        return (batch.to_pandas() if batch else pd.DataFrame(columns=f.schema_arrow.names)),[]
    raise ValueError('仅支持 CSV、TSV、XLSX、Parquet')

def stamp(path):
    s=path.stat()
    return str(path),s.st_size,s.st_mtime_ns

def slice_table(raw,first):
    view=raw.iloc[first-1:].copy(deep=False)
    view.columns=_names(raw.iloc[0])
    return view.reset_index(drop=True)

def _prepare(raw,typed,start):
    if not len(raw.columns):raise ValueError('没有可读取的列')
    if typed:
        view=raw.copy(deep=False)
        view.columns=_names(raw.columns)
        return view,1,1,[],[]
    if not len(raw):raise ValueError('空白工作表')
    auto=_detect(raw)
    first=int(start or auto)
    if first<2 or first>len(raw)+1:raise ValueError(f'数据起始行应在第 2 行与第 {len(raw)+1} 行之间')
    view=slice_table(raw,first)
    labels=[text(v) for v in raw.iloc[1]] if auto>=3 and first>=3 else []
    units=[text(v) for v in raw.iloc[2]] if auto==4 and first>=4 else []
    return view,auto,first,labels,units

def preview(path,sheet=0,start=0):
    signature=stamp(path)
    start=int(start or 0)
    if start<0 or start>1048576:raise ValueError('请填写有效的行号')
    raw,sheets=_read(path,sheet,256+start)
    typed=path.suffix.lower()=='.parquet'
    view,auto,first,labels,units=_prepare(raw,typed,start)
    meta=metadata(view,labels,units)
    def values(frame):return frame.iloc[:,:80].astype('string').fillna('').values.tolist()
    return dict(cols=list(view.columns),meta=meta,sheets=sheets,rows=values(view.head(60)),auto=auto,start=first,
                notes=values(raw.iloc[1:min(first-1,4)]) if not typed else [],typed=typed,version=str(signature[1:]))

@lru_cache(maxsize=1)
def _full(signature,sheet):
    raw,_=_read(Path(signature[0]),sheet,None)
    if stamp(Path(signature[0]))!=signature:raise ValueError('读取期间数据已变化，请重新预览')
    return raw

_lock=threading.Lock()
def frame(path,sheet,start,version):
    signature=stamp(path)
    if version and version!=str(signature[1:]):raise ValueError('文件已更新，请刷新预览后重新计算')
    with _lock:raw=_full(signature,sheet)
    view=interpret(raw,path.suffix.lower()=='.parquet',start)
    if view.empty:raise ValueError('所选起始行后没有数据，请检查行号')
    return view


def metadata(view,labels,units):
    meta=[]
    for i,k in enumerate(view.columns):
        label=labels[i] if labels else ''
        unit=units[i] if units and units[i] not in ('没有单位','无单位') else ''
        meta.append(dict(key=k,label=label,unit=unit,kind=_kind(k,label,view[k].head(200))))
    return meta

@dataclass(frozen=True)
class Selection:
    # Only the local adapter can construct this after checking the selected path.
    path: Path
    start: int = 0
    version: str = ''

def interpret(raw,typed,start=0):
    df,auto,first,labels,units=_prepare(raw,typed,start)
    df.attrs['layout']=dict(start=first,auto=auto,meta=metadata(df,labels,units))
    return df
