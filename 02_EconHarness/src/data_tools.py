import json,hashlib
from project import digest


def source(root,file):
    folder=(root/'data').resolve()
    path=(folder/file).resolve()
    if not path.exists() and isinstance(file,str) and file.startswith(('data/', 'data'+chr(92))):
        path=(folder/file[5:]).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        raise ValueError('unknown data path')
    return path

def headers(root,file,sheet=0,offset=0,encoding="utf-8-sig"):
    """file (.xlsx/.csv/.tsv or .txt field dictionary), optional sheet index/name and offset. Fast first-row names, no full table or sample."""
    if type(offset)!=int or offset<0 or type(sheet) not in (int,str):
        raise ValueError('invalid offset or sheet')
    path=source(root,file)
    ext=path.suffix.lower()
    if ext=='.txt':
        import re
        with path.open(encoding=encoding) as stream:
            names=[m.group(1) for line in stream if (m:=re.match(r'^\s*(\w+)\s*\[',line))]
        if names:
            return dict(kind='dictionary',fields=names[offset:offset+40],field_count=len(names),cache_hit=False)
    if ext in ('.csv','.tsv'):
        import pandas as pd
        if sheet!=0:
            raise ValueError('text tables have no sheets')
        cols=list(pd.read_csv(path,nrows=0,sep=',' if ext=='.csv' else chr(9),encoding=encoding).columns)
        return dict(sheets=[],column_count=len(cols),columns=cols[offset:offset+40],cache_hit=False)
    if ext!='.xlsx':
        raise ValueError('headers expects a table. For field notes use dictionary_matches or read the text directly.')
    key=hashlib.sha256(json.dumps([digest(path),sheet,'header-v1']).encode()).hexdigest()
    cache=root/'cache'
    cache.mkdir(exist_ok=True)
    dest=cache/(key+'.json')
    hit=dest.is_file()
    if hit:
        info=json.loads(dest.read_text('utf8'))
    else:
        import pandas as pd
        with pd.ExcelFile(path,engine='openpyxl') as book:
            frame=book.parse(sheet_name=sheet,nrows=0)
            info=dict(sheets=book.sheet_names[:20],columns=list(map(str,frame.columns)))
        dest.write_text(json.dumps(info),'utf8')
    cols=info['columns']
    return dict(sheets=info['sheets'],column_count=len(cols),columns=cols[offset:offset+40],cache_hit=hit)


def sheets(root,file):
    """file: list Excel sheet names without reading rows"""
    import pandas as pd
    with pd.ExcelFile(source(root,file)) as xf:
        return dict(sheets=xf.sheet_names[:80],total=len(xf.sheet_names))

def frame(root,file,sheet=0,encoding='utf-8-sig'):
    import pandas as pd
    p=source(root,file)
    ext=p.suffix.lower()
    key=hashlib.sha256(json.dumps([digest(p),ext,sheet,encoding,'v1']).encode()).hexdigest()
    cache=root/'cache'
    cache.mkdir(exist_ok=True)
    dest=cache/(key[:32]+'.parquet')
    if dest.exists():
        try:
            return pd.read_parquet(dest),True
        except Exception:
            pass
    if ext in ('.csv','.tsv','.txt'):
        df=pd.read_csv(p,sep=',' if ext=='.csv' else '\t',encoding=encoding,
                       dtype='string',keep_default_na=False,na_values=[''])
    elif ext=='.xlsx':
        df=pd.read_excel(p,sheet_name=sheet,dtype='string',keep_default_na=False,na_values=[''])
    elif ext=='.parquet':
        df=pd.read_parquet(p)
    else:
        raise ValueError('unsupported profile format')
    df.columns=df.columns.map(str)
    try:
        df.to_parquet(dest,index=False)
    except OSError:
        pass
    return df,False

def profile(root,file,sheet=0,encoding='utf-8-sig',offset=0):
    """file, optional sheet name or index, encoding, column offset. CSV/XLSX/TSV/Parquet."""
    if type(offset)!=int or offset<0:
        raise ValueError('invalid offset')
    df,hit=frame(root,file,sheet,encoding)
    return dict(rows=len(df),columns=list(df.columns[offset:offset+40]),column_count=len(df.columns),cache_hit=hit)

def fields(root,file,columns,sheet=0,encoding='utf-8-sig'):
    """file, columns (1-10 names), optional sheet, encoding. Empty cells only count as missing."""
    import pandas as pd
    if not isinstance(columns,list) or not 1<=len(columns)<=10:
        raise ValueError('select 1-10 fields')
    df,hit=frame(root,file,sheet,encoding)
    result={}
    for name in columns:
        x=df[name].dropna()
        result[name]=dict(nonempty=len(x),missing=len(df)-len(x),unique=int(x.nunique()),
            numeric_parseable=int(pd.to_numeric(x,errors='coerce').notna().sum()))
    return dict(fields=result,cache_hit=hit)

def sample(root,file,columns,sheet=0,encoding='utf-8-sig',limit=5):
    """Explicitly enabled only. file, columns (1-5), optional limit (1-5), sheet, encoding."""
    if type(limit)!=int or not 1<=limit<=5 or not isinstance(columns,list) or not 1<=len(columns)<=5:
        raise ValueError('sample limit')
    df,hit=frame(root,file,sheet,encoding)
    data=df[columns].head(limit).astype('string').apply(lambda x:x.str.slice(0,100))
    return dict(records=json.loads(data.to_json(orient='records')),cache_hit=hit)

def remember(s,step,result):
    name=step['tool']
    if name not in ('profile','sheets','fields','headers'):
        return
    args=step.get('args',{})
    key=json.dumps([name,args],sort_keys=True,ensure_ascii=False)
    facts=s.setdefault('observations',{})
    seen=key in facts
    facts.pop(key,None)
    facts[key]={k:v for k,v in result.items() if k not in ('cache_hit','level')}
    if seen:
        result['repeat']=True

def summary(s,limit=3200):
    out={}
    for k,v in reversed(list(s.get('observations',{}).items())):
        record=json.dumps([k,v],ensure_ascii=False)
        if len(record)<=limit:
            out[k]=v
            limit-=len(record)
    return out

