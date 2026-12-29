import table_io
from conversation import start_row
import json,hashlib
from project import digest, Path


from research_inputs import logical, expected_hash

def source(root,file):
    if (root/'references.json').is_file():
        import research_inputs
        refs=research_inputs.refs_for(root)
        key=Path(file).as_posix()
        if key not in refs:key=key.removeprefix('data/')
        if key in refs:return research_inputs.access(root,key)
    folder=(root/'data').resolve()
    path=(folder/file).resolve()
    if not path.exists() and isinstance(file,str) and file.startswith(('data/', 'data'+chr(92))):
        path=(folder/file[5:]).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        raise ValueError('unknown data path')
    return path

def headers(root,file,sheet=0,offset=0,encoding="utf-8-sig"):
    """file (.xlsx/.csv/.tsv or .txt field dictionary), optional sheet index/name and offset. 字段及推断类型。start 是首条数据所在行（从 1 开始），自写代码跳过字段名后的说明行；不返回样本。"""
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
    if ext not in table_io.FORMATS:
        raise ValueError('headers expects a table or a field dictionary')
    start=start_row(root,path,sheet)
    key=hashlib.sha256(json.dumps([digest(path),ext,sheet,encoding,start,'layout-v2']).encode()).hexdigest()
    cache=root/'cache'
    cache.mkdir(exist_ok=True)
    dest=cache/(key+'.json')
    hit=dest.is_file()
    if hit:
        info=json.loads(dest.read_text('utf8'))
    else:
        raw,names=table_io._read(path,sheet,256+start,encoding)
        df=table_io.interpret(raw,ext=='.parquet',start)
        info=dict(sheets=names[:20],columns=list(df.columns),**df.attrs['layout'])
        dest.write_text(json.dumps(info,ensure_ascii=False),'utf8')
    cols=info['columns']
    if (root/'references.json').is_file():
        import research_inputs
        research_inputs.observe_header(root,path,sheet,cols,info['start'])
    return dict(sheets=info['sheets'],column_count=len(cols),columns=cols[offset:offset+40],
                start=info['start'],meta=info['meta'][offset:offset+40],cache_hit=hit)


def sheets(root,file):
    """file: list Excel sheet names without reading rows"""
    import pandas as pd
    with pd.ExcelFile(source(root,file)) as xf:
        return dict(sheets=xf.sheet_names[:80],total=len(xf.sheet_names))

def frame(root,file,sheet=0,encoding='utf-8-sig'):
    import pandas as pd
    if isinstance(file,table_io.Selection):
        return table_io.frame(file.path,sheet,file.start,file.version),False
    p=source(root,file)
    ext=p.suffix.lower()
    sha=digest(p)
    start=start_row(root,p,sheet)
    key=hashlib.sha256(json.dumps([str(file),sha,ext,sheet,encoding,start,'layout-v2']).encode()).hexdigest()
    cache=root/'cache'
    cache.mkdir(exist_ok=True)
    dest=cache/(key[:32]+'.parquet')
    layout=dest.with_suffix('.layout.json')
    if dest.exists() and layout.exists():
        try:
            df=pd.read_parquet(dest)
            df.attrs['layout']=json.loads(layout.read_text('utf8'))['layout']
            return df,True
        except (OSError,ValueError,KeyError):
            pass
    raw,_=table_io._read(p,sheet,None,encoding)
    df=table_io.interpret(raw,ext=='.parquet',start)
    if digest(p)!=sha:
        raise ValueError('读取期间数据已变化')
    try:
        df.to_parquet(dest,index=False)
        layout.write_text(json.dumps(dict(file=str(file),sheet=sheet,sha256=sha,encoding=encoding,
            rows=len(df),layout=df.attrs['layout']),ensure_ascii=False),'utf8')
    except OSError:
        pass
    return df,False

def profile(root,file,sheet=0,encoding='utf-8-sig',offset=0):
    """file, optional sheet name or index, encoding, column offset. CSV/XLSX/TSV/Parquet. start 为首条数据行（1 起算），meta 为推断信息。"""
    if type(offset)!=int or offset<0:
        raise ValueError('invalid offset')
    df,hit=frame(root,file,sheet,encoding)
    layout=df.attrs['layout']
    return dict(rows=len(df),columns=list(df.columns[offset:offset+40]),column_count=len(df.columns),
                start=layout['start'],meta=layout['meta'][offset:offset+40],cache_hit=hit)

def fields(root,file,columns,sheet=0,encoding='utf-8-sig'):
    """file, columns (1-10 names), optional sheet, encoding. Empty cells only count as missing."""
    import pandas as pd
    if not isinstance(columns,list) or not 1<=len(columns)<=10:
        raise ValueError('select 1-10 fields')
    df,hit=frame(root,file,sheet,encoding)
    result={}
    for name in columns:
        if name not in df:
            result[name]=dict(error='找不到该列')
            continue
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
    facts[key]={k:v for k,v in result.items() if k not in ('cache_hit','level','meta')}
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

