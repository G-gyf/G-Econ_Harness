"""Versioned named frames and portable pandas recipes."""
import inspect,json,re,shutil
from pathlib import Path
from project import digest,save
import data_tools as dt
from variables import _derive
from stat_ops import _statistics

from table_io import _read, _names, slice_table
import table_io

def read_dataset(file,sheet,encoding,start):
    path=Path('data')/file
    raw,_=_read(path,sheet,None,encoding)
    if path.suffix.lower()=='.parquet':
        raw.columns=_names(raw.columns)
        return raw
    return slice_table(raw,start)

def _filter(table,column,op,value,numeric,missing):
    import pandas as pd
    import operator
    if missing not in ('keep','drop','error') or type(numeric)!=bool:
        raise ValueError('specify numeric boolean and missing keep/drop/error')
    x=table[column]
    null=x.isna()
    if missing=='error' and null.any():
        raise ValueError('missing filter values')
    if numeric:
        x=pd.to_numeric(x,errors='raise')
    else:
        x=x.astype('string')
    compare={'eq':operator.eq,'ne':operator.ne,'gt':operator.gt,'ge':operator.ge,
             'lt':operator.lt,'le':operator.le}
    if op=='in':
        if not isinstance(value,list):
            raise ValueError('in requires list')
        values=value
    else:
        values=[value]
    if any(type(v) not in ((int,float) if numeric else (str,)) for v in values):
        raise ValueError('value type conflicts with numeric')
    mask=x.isin(value) if op=='in' else compare[op](x,value)
    return table.loc[mask.mask(null,missing=='keep')].reset_index(drop=True)

def _join(left,right,keys,how,relationship):
    if how not in ('left','inner') or relationship not in ('1:1','m:1','1:m'):
        raise ValueError('specify how and relationship')
    if not isinstance(keys,list) or not keys or len(set(keys))!=len(keys):
        raise ValueError('invalid keys')
    a,b=left.copy(),right.copy()
    for table in (a,b):
        for k in keys:
            col=table[k].astype('string')
            if col.isna().any() or col.str.strip().eq('').any():
                raise ValueError('missing join key')
            table[k]=col
    out=a.merge(b,on=keys,how=how,validate=relationship,suffixes=('_left','_right'))
    if not out.columns.is_unique:
        raise ValueError('ambiguous merged columns')
    return out

def registry(root):
    p=root/'datasets.json'
    return json.loads(p.read_text('utf8')) if p.exists() else {}

def fetch(root,name):
    import pandas as pd
    item=registry(root)[name]
    p=root/'frames'/item['path']
    if digest(p)!=item['sha256']:
        raise ValueError('dataset fingerprint mismatch')
    return pd.read_parquet(p)

def recipe(root,names):
    records=registry(root)
    needed=set()
    def visit(name):
        if name not in needed:
            needed.add(name)
            for parent in records[name]['parents']:
                visit(parent)
    for name in names:
        visit(name)
    lines=['from pathlib import Path','import pandas as pd','tables = {}']
    if any(records[n]['operation']=='load_dataset' for n in needed):
        for fn in (table_io.text,table_io._names,table_io._read,table_io.slice_table):
            lines.append(inspect.getsource(fn))
    funcs={'load_dataset':read_dataset,'filter_rows':_filter,'merge_datasets':_join,'derive':_derive,'statistics':_statistics}
    for op,fn in funcs.items():
        if any(records[n]['operation']==op for n in needed):
            lines.append(inspect.getsource(fn))
    for name,item in records.items():
        if name not in needed:
            continue
        refs=[f'tables[{p!r}]' for p in item['parents']]
        if item['operation'] in ('derive','statistics'):
            args=refs+[f'{k}={v!r}' for k,v in item['parameters'].items()]
            lines.append(f"tables[{name!r}], _ = {funcs[item['operation']].__name__}("+', '.join(args)+')')
            continue
        args=refs+[repr(v) for v in item['parameters'].values()]
        lines.append(f"tables[{name!r}] = {funcs[item['operation']].__name__}("+', '.join(args)+')')
    lines.append('tables = {k: tables[k] for k in '+repr(names)+'}')
    return '\n\n'.join(lines)+'\n'

def register(root,name,df,operation,parents,parameters,**facts):
    index=registry(root)
    if not re.fullmatch(r'[\w-]{1,48}',name) or name in index:
        raise ValueError('use a new dataset name (1-48 letters, digits, _ or -)')
    folder=root/'frames'
    folder.mkdir(exist_ok=True)
    path=folder/f'd{len(index)+1}.parquet'
    df.to_parquet(path,index=False)
    index[name]=dict(operation=operation,parents=parents,parameters=parameters,
                     rows=len(df),columns=list(df.columns),path=path.name,sha256=digest(path),**facts)
    save(root/'datasets.tmp',index)
    (root/'datasets.tmp').replace(root/'datasets.json')
    try:
        text=recipe(root,[name])+f"tables[{name!r}].to_parquet('dataset.parquet',index=False)\n"
        (folder/path.with_suffix('.py').name).write_text(text,'utf8')
    except Exception:
        del index[name]
        save(root/'datasets.json',index)
        raise
    return dict(dataset=name,rows=len(df),columns=list(df.columns[:40]),**facts)

def load_dataset(root,file,name,sheet=0,encoding='utf-8-sig'):
    """file, name (new table), optional sheet, encoding. CSV/XLSX text fields preserve leading zeros."""
    path=dt.source(root,file)
    file=dt.logical(root,path)
    df,hit=dt.frame(root,file,sheet,encoding)
    start=df.attrs.pop('layout')['start']
    return register(root,name,df,'load_dataset',[],dict(file=file,sheet=sheet,encoding=encoding,start=start),
                    source_sha256=digest(path),cache_hit=hit,start=start)

def filter_rows(root,source,name,column,op,value,numeric,missing):
    """source table, new name, column, op eq/ne/gt/ge/lt/le/in, value, numeric bool, missing keep/drop/error."""
    df=fetch(root,source)
    params=dict(column=column,op=op,value=value,numeric=numeric,missing=missing)
    out=_filter(df,**params)
    return register(root,name,out,'filter_rows',[source],params,before=len(df),removed=len(df)-len(out))

def merge_datasets(root,left,right,name,keys,how,relationship):
    """left/right table names, new name, keys list, how left/inner, relationship 1:1/m:1/1:m. Reject missing keys."""
    a,b=fetch(root,left),fetch(root,right)
    params=dict(keys=keys,how=how,relationship=relationship)
    out=_join(a,b,**params)
    def ids(df):
        return list(df[keys].astype('string').itertuples(index=False,name=None))
    x,y=ids(a),ids(b)
    xs,ys=set(x),set(y)
    return register(root,name,out,'merge_datasets',[left,right],params,
                    left_rows=len(a),right_rows=len(b),left_unmatched=sum(k not in ys for k in x),
                    right_unmatched=sum(k not in xs for k in y))

def program(root,action):
    names=action.get('datasets',[])
    if not names:
        return action['code'],action['code']
    if not isinstance(names,list) or not all(isinstance(n,str) for n in names):
        raise ValueError('datasets must be a list')
    runtime='import pandas as pd\ntables={}\n'
    for n in names:
        item=registry(root)[n]
        p=root/'frames'/item['path']
        if digest(p)!=item['sha256']:
            raise ValueError('dataset changed')
        runtime+=f'tables[{n!r}]=pd.read_parquet({str(p.resolve())!r})\n'
    return runtime+action['code'],recipe(root,names)+action['code']


def derive(root,source,name,**params):
    df=fetch(root,source)
    out,metrics=_derive(df,**params)
    return register(root,name,out,'derive',[source],params,
                    computed=dict(source=source,**params),**metrics)

def construct_variable(root,source,name,variable,formula,zero,missing):
    """source table, new table name, new variable, arithmetic formula (field names + - * / parentheses), zero and missing each na/error."""
    return derive(root,source,name,variable=variable,method='formula',formula=formula,zero=zero,missing=missing)

def panel_change(root,source,name,variable,column,entity,year,method,periods,zero,missing):
    """source, new name, new variable, column, entity ID list, year column, method lag/lead/difference/growth, periods exact calendar years, zero and missing na/error. Growth=x/lag-1."""
    return derive(root,source,name,variable=variable,method=method,column=column,
                  entity=entity,year=year,periods=periods,zero=zero,missing=missing)

def stats(root,source,name,method,columns,by,**options):
    df=fetch(root,source)
    params=dict(method=method,columns=columns,by=by,options=options)
    out,facts=_statistics(df,**params)
    # Persist the full audit locally; only counts enter model context.
    facts['boundaries']=json.loads(json.dumps(facts['boundaries'],default=str,allow_nan=False))
    result=register(root,name,out,'statistics',[source],params,computed=dict(source=source,**params),**facts)
    result['boundary_count']=len(result.pop('boundaries'))
    return result

def winsorize(root,source,name,columns,by,lower,upper):
    """source, new name, columns list, by list ([] global), lower/upper probabilities. Clip; preserve rows."""
    return stats(root,source,name,'winsorize',columns,by,lower=lower,upper=upper)

def standardize(root,source,name,columns,by,ddof):
    """source, new name, columns list, by list ([] global), ddof 0 population/1 sample. Z-scores; constant or insufficient groups become NA."""
    return stats(root,source,name,'standardize',columns,by,ddof=ddof)

def trim(root,source,name,columns,by,lower,upper):
    """source, new name, columns list, by list, lower/upper probabilities. Drop rows outside any original bounds."""
    return stats(root,source,name,'trim',columns,by,lower=lower,upper=upper)

def quantile(root,source,name,columns,by,probabilities):
    """source, new name, columns, by ([] global), probabilities list. Linear (n-1)p, long table."""
    return stats(root,source,name,'quantile',columns,by,probabilities=probabilities)

def describe_table(root,source,name,columns,by,ddof):
    """source, new name, columns, by ([] global), ddof 0/1. Long table by field, n/missing, mean/sd and five-number summary."""
    return stats(root,source,name,'describe_table',columns,by,ddof=ddof)

def group_statistics(root,source,name,columns,by,metrics,ddof):
    """source, new name, columns, by, metrics list from n missing mean sd min p25 median p75 max, ddof 0/1."""
    return stats(root,source,name,'group_statistics',columns,by,metrics=metrics,ddof=ddof)

def correlation(root,source,name,columns,by,kind,missing):
    """source, new name, columns, by, kind pearson/spearman, missing pairwise/listwise. Long matrix with n."""
    return stats(root,source,name,'correlation',columns,by,kind=kind,missing=missing)

def rank_group(root,source,name,column,by,variable,groups,ties,rank):
    """source, new name, column, by, variable prefix, groups 2..100, ties lower/upper at cuts, rank min/max/average/dense. Ascending."""
    return stats(root,source,name,'rank_group',[column],by,variable=variable,groups=groups,ties=ties,rank=rank)

STAT_TOOLS=(winsorize,standardize,trim,quantile,describe_table,group_statistics,correlation,rank_group)
