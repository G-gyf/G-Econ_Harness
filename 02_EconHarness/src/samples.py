"""Explicit member checks. No row-level data in tool responses."""
import hashlib,json
from data_tools import frame

def members(df,keys):
    if not isinstance(keys,list) or not keys or not all(isinstance(k,str) for k in keys) or len(set(keys))!=len(keys):
        raise ValueError('provide distinct key column names')
    x=df[keys].astype('string')
    missing=x.isna().any(axis=1)
    for k in keys:
        missing |= x[k].str.strip().eq('').fillna(True)
    valid=x.loc[~missing]
    ids=set(valid.itertuples(index=False,name=None))
    fingerprint=hashlib.sha256(json.dumps([keys,sorted(ids)],ensure_ascii=False).encode()).hexdigest()
    stats=dict(rows=len(df),distinct=len(ids),missing_keys=int(missing.sum()),
               duplicate_excess=len(valid)-len(ids),membership_sha256=fingerprint)
    return ids,stats

def clean(stats):
    return not (stats['duplicate_excess'] or stats['missing_keys'])

def check_keys(root,file,keys,sheet=0,encoding='utf-8-sig'):
    """file, keys (column list), optional sheet, encoding. Check unique complete keys."""
    df,hit=frame(root,file,sheet,encoding)
    _,stats=members(df,keys)
    return dict(**stats,cache_hit=hit,level='PASS' if clean(stats) else 'WARN')

def compare(left,right,keys,policy):
    a,b=members(left,keys)
    c,d=members(right,keys)
    rules={'fixed':a==c,'subset':c<=a,'observe':True}
    if policy not in rules:
        raise ValueError('unknown sample policy')
    level='PASS'
    if not clean(b) or not clean(d):
        level='WARN' if policy=='observe' else 'FAIL'
    elif not rules[policy]:
        level='FAIL'
    elif a!=c:
        level='INFO'
    return dict(before=b,after=d,added=len(c-a),removed=len(a-c),policy=policy,level=level)

def compare_samples(root,before,after,keys,policy='observe',before_sheet=0,after_sheet=0):
    """before, after input filenames, keys list, policy observe/fixed/subset, optional before_sheet, after_sheet."""
    a,_=frame(root,before,before_sheet)
    b,_=frame(root,after,after_sheet)
    return compare(a,b,keys,policy)

def gate(root,state,contract):
    import pandas as pd
    missing=set(contract.get('required',[]))-state.get('research',{}).keys()
    if missing:
        raise ValueError('missing declarations: '+str(sorted(missing)))
    for rule in contract.get('samples',[]):
        folder=(root/'output').resolve()
        p=(folder/rule['output']).resolve()
        if not p.is_relative_to(folder) or not p.is_file():
            raise ValueError('missing output table')
        if p.suffix.lower()=='.csv':
            df=pd.read_csv(p,dtype='string',keep_default_na=False)
        elif p.suffix.lower()=='.parquet':
            df=pd.read_parquet(p)
        else:
            raise ValueError('output must be csv or parquet')
        source,_=frame(root,rule['input'],rule.get('sheet',0))
        result=compare(source,df,rule['keys'],rule['policy'])
        state.setdefault('member_checks',[]).append(dict(round=state['rounds'],rule=rule,result=result))
        if result['level']=='FAIL':
            raise ValueError('sample constraint violated: '+str({k:result[k] for k in ('added','removed','after')}))


def merge_audit(root,left,right,keys,how,relationship,left_sheet=0,right_sheet=0):
    """Input files left,right, keys list, how inner/left, relationship 1:1/m:1/1:m. Report projected counts only."""
    from collections import Counter
    if how not in ('inner','left') or relationship not in ('1:1','m:1','1:m'):
        raise ValueError('specify join and expected cardinality')
    def counts(file,sheet):
        df,_=frame(root,file,sheet)
        _,stats=members(df,keys)
        if stats['missing_keys']:
            raise ValueError('resolve missing join keys first')
        return Counter(df[keys].astype('string').itertuples(index=False,name=None))
    a,b=counts(left,left_sheet),counts(right,right_sheet)
    invalid=(relationship[0]=='1' and any(n>1 for n in a.values())) or (
        relationship[-1]=='1' and any(n>1 for n in b.values()))
    return dict(level='FAIL' if invalid else 'PASS',left_only=sum(a[k] for k in a.keys()-b.keys()),
                right_only=sum(b[k] for k in b.keys()-a.keys()),
                projected_rows=sum(n*b.get(k,int(how=='left')) for k,n in a.items()))

def describe(root,file,column,ddof,sheet=0,encoding='utf-8-sig'):
    """file, column (one name or list of 1-10), ddof=0/1, optional sheet, encoding. Raw values. List returns per-column statistics/errors under fields."""
    import pandas as pd
    from stat_ops import _statistics
    if type(ddof)!=int or ddof not in (0,1):
        raise ValueError('ddof must be 0 or 1')
    batch=isinstance(column,list)
    cols=column if batch else [column]
    if not 1<=len(cols)<=10 or not all(isinstance(c,str) for c in cols):
        raise ValueError('select 1-10 fields')
    df,hit=frame(root,file,sheet,encoding)
    layout=df.attrs['layout']
    kinds={m['key']:m['kind'] for m in layout['meta']}
    def one(k):
        if k not in df:
            raise ValueError('找不到该列')
        if kinds[k] in ('代码','日期','分类','文本'):
            raise ValueError(kinds[k]+'字段，不计算均值')
        series=df[k]
        x=series.dropna()
        if not len(x):
            raise ValueError('整列为空')
        numeric=pd.to_numeric(x,errors='coerce').astype(float)
        bad=~numeric.between(-float('inf'),float('inf'),inclusive='neither')
        if bad.any():
            pos=int(bad.to_numpy().argmax())
            row=int(series.notna().to_numpy().nonzero()[0][pos])+layout['start']
            raise ValueError(f'有 {int(bad.sum())} 个非数值或无穷值，首个在第 {row} 行。此列未统计')
        table,_=_statistics(df[[k]],'describe_table',[k],[],dict(ddof=ddof))
        record=table.to_dict('records')[0]
        record.pop('field')
        return dict({key:None if pd.isna(v) else v for key,v in record.items()},ddof=ddof)
    if not batch:
        return dict(one(column),cache_hit=hit)
    results={}
    for k in cols:
        try:
            results[k]=one(k)
        except (ValueError,TypeError,OverflowError) as error:
            results[k]=dict(error=str(error)[:180])
    return dict(fields=results,cache_hit=hit)
