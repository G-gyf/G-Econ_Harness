"""Independent checks on the rows a program reports using. No grading inputs."""
import re

GUIDES={
    'prediction':"audit_frame('prediction',已用行,released='实际公开时间列',cutoff='决策时间列',inclusive=False) 等时点允许才 True，时间用同尺度数字或 ISO",
    'sample':"audit_frame('sample',样本A,样本B,keys=['主键列']) 比较成员，键须完整唯一",
    'time':"audit_frame('time',结果表,完整历史,keys=['实体列'],year='年份列',value='原始列',result='结果列',method='lag',periods=1) 支持 lag/difference/growth，自然年",
    'tails':"audit_frame('tails',缩尾后,缩尾前,keys=['主键列'],columns=['处理列'],by=[],lower=.01,upper=.99) 线性分位，按实际参数填，若只报子样本加 subset=True",
    'identity':"audit_frame('identity',配对表,身份表,security='证券列',entity='企业列',year='年份列',previous='实际历史证券列',periods=1) 无跨期时省略后两项",
}

def guide(questions):
    return ['run_code 中按需直接调用以下函数，传实际 DataFrame，第二张表也可填输入文件名。仅交核验列，不改交付文件，勿为此另跑。']+[
        GUIDES[k] for k in questions if k in GUIDES]

def outcome(rows,errors=0,unknown=0,**details):
    return dict(level='FAIL' if errors else 'WARN' if unknown or not rows else 'PASS',
                rows=int(rows),errors=int(errors),unverified=int(unknown),**details)

def numeric(series):
    import numpy as np
    import pandas as pd
    x=pd.to_numeric(series,errors='raise').astype(float)
    if not np.isfinite(x.dropna()).all():
        raise ValueError('非有限值，须核对原始数据')
    return x

def require(names):
    if not isinstance(names,list) or not names or not all(isinstance(k,str) and k.strip() for k in names) or len(set(names))!=len(names):
        raise ValueError('列名须明确且不重复')

def indexed(df,keys):
    require(keys)
    ids=df[keys].astype('string')
    if ids.isna().any().any() or any(ids[k].str.strip().eq('').any() for k in keys) or ids.duplicated().any():
        raise ValueError('核验键缺失或重复，无法唯一对齐')
    return df.assign(**{k:ids[k] for k in keys}).set_index(keys)

def years(col):
    y=numeric(col)
    if not (y.between(1000,9999)&y.mod(1).eq(0)).all():
        raise ValueError('须提供四位自然年')
    return y.astype(int)

def prediction(actual,reference,released,cutoff,inclusive,keys=None):
    import pandas as pd
    require([released,cutoff])
    if type(inclusive)!=bool:
        raise ValueError('需明确同一时点是否可用')
    if reference is not None:
        require(keys)
        source=indexed(reference,keys)
        used=indexed(actual,keys)
        a=source[released].reindex(used.index)
        b=used[cutoff]
    else:
        a,b=actual[released],actual[cutoff]
    stamps=pd.concat([a,b],ignore_index=True).astype('string').str.strip().replace('',pd.NA)
    if stamps.str.fullmatch(r'[+-]?\d+(\.\d+)?').fillna(True).all():
        stamps=numeric(stamps)
    else:
        # Reject mixed precisions or timezone assumptions; convert only explicit offsets.
        valid=stamps.dropna()
        if not valid.str.fullmatch(r'\d{4}-\d{2}-\d{2}([T ]\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:?\d\d)?)?').all():
            raise ValueError('公开时间和决策时间须使用同尺度数字或 ISO 日期时间')
        if valid.str.len().eq(10).nunique()>1 or valid.str.contains(r'(?:Z|[+-]\d\d:?\d\d)$').nunique()>1:
            raise ValueError('时间精度或时区信息不一致')
        stamps=pd.to_datetime(stamps,format='ISO8601',utc=True,errors='coerce')
    start=stamps.iloc[:len(a)]
    stop=stamps.iloc[len(a):].reset_index(drop=True)
    known=start.notna()&stop.notna()
    future=int((known&(start>stop)).sum())
    equal=int((known&(start==stop)).sum())
    return outcome(len(a),future+(0 if inclusive else equal),(~known).sum(),
                   future=future,equal=equal,inclusive=inclusive)

def sample(actual,reference,keys):
    import samples
    result=samples.compare(reference,actual,keys,'fixed')
    if not all(samples.clean(result[k]) for k in ('before','after')):
        raise ValueError('样本主键缺失或重复，请先明确观测单位')
    return outcome(len(actual),result['removed']+result['added'],added=result['added'],
                   removed=result['removed'],reference_rows=len(reference))

def time(actual,reference,keys,year,value,result,method,periods):
    import numpy as np
    import pandas as pd
    require(keys)
    require(keys+[year,value])
    require(keys+[year,result])
    if type(periods)!=int or not 1<=periods<=9999 or method not in ('lag','growth','difference'):
        raise ValueError('需明确正整数年数和变换方法')
    ref=indexed(reference.assign(**{year:years(reference[year])}),keys+[year])
    out=indexed(actual.assign(**{year:years(actual[year])}),keys+[year])
    lookup=out.index.to_frame(index=False)
    lookup[year]=(lookup[year].astype(int)-periods).astype(str)
    previous=pd.MultiIndex.from_frame(lookup)
    x=numeric(ref[value])
    prior=x.reindex(previous).to_numpy()
    current=x.reindex(out.index).to_numpy()
    known=out.index.isin(ref.index)
    if method=='growth':
        known &= prior!=0
        prior=current/np.where(prior==0,np.nan,prior)-1
    elif method=='difference':
        prior=current-prior
    mismatch=~np.isclose(prior,numeric(out[result]),rtol=1e-10,atol=1e-12,equal_nan=True)
    return outcome(len(out),(known&mismatch).sum(),(~known).sum(),missing_year=int((~previous.isin(ref.index)).sum()),method=method)

def tails(actual,reference,keys,columns,by,lower,upper,subset=False):
    import numpy as np
    require(keys)
    require(columns)
    if not isinstance(by,list) or type(subset)!=bool or type(lower) not in (int,float) or type(upper) not in (int,float) or not 0<=lower<upper<=1:
        raise ValueError('缩尾分组或分位点不明确')
    require(by+columns)
    if set(columns)&set(keys):
        raise ValueError('处理列不能是匹配键')
    raw=indexed(reference,keys)
    final=indexed(actual,keys)
    extra=len(final.index.difference(raw.index))
    lost=len(raw.index.difference(final.index))
    if extra or (lost and not subset):
        return outcome(len(final),extra+lost,added=extra,removed=lost)
    groups=[raw.index.get_level_values(k).to_series(index=raw.index) if k in keys else raw[k] for k in by]
    if any(g.isna().any() for g in groups):
        raise ValueError('缩尾分组存在空值')
    errors={}
    for col in columns:
        x=numeric(raw[col])
        def bound(p):
            return x.groupby(groups).transform('quantile',q=p,interpolation='linear') if groups else x.quantile(p)
        expected=x.clip(bound(lower),bound(upper)).reindex(final.index)
        errors[col]=int((~np.isclose(expected,numeric(final[col]),rtol=1e-10,atol=1e-12,equal_nan=True)).sum())
    return outcome(len(final),sum(errors.values()),columns=errors,reference_rows=len(raw),
                   groups=len(reference[by].drop_duplicates()) if by else 1)

def identity(actual,reference,security,entity,year,previous=None,periods=0):
    import pandas as pd
    require([security,entity,year]+([previous] if previous is not None else []))
    if type(periods)!=int or not 0<=periods<=9999 or bool(periods)!=(previous is not None):
        raise ValueError('历史证券列须对应明确的正整数年数')
    mapping=indexed(reference.assign(**{year:years(reference[year])}),[security,year])
    issuer=mapping[entity].astype('string').str.strip().replace('',pd.NA)
    def matched(key,offset):
        idx=pd.MultiIndex.from_arrays([actual[key].astype('string'),(years(actual[year])-offset).astype(str)])
        return issuer.reindex(idx).reset_index(drop=True)
    current=matched(security,0)
    declared=actual[entity].astype('string').str.strip().replace('',pd.NA)
    prior=matched(previous,periods) if previous else current
    wrong=current.ne(declared).fillna(False)
    cross=current.ne(prior).fillna(False)
    unknown=(current.isna()|prior.isna()|declared.isna())&~(wrong|cross)
    return outcome(len(actual),(wrong|cross).sum(),unknown.sum(),
                   wrong_entity=int(wrong.sum()),cross_entity=int(cross.sum()))

CHECKS=dict(prediction=prediction,sample=sample,time=time,tails=tails,identity=identity)

def check(kind,actual,reference=None,**opts):
    """A missing or ambiguous mapping is never a clean bill of health."""
    try:
        if kind not in CHECKS or actual.empty or (kind!='prediction' and reference is None):
            raise ValueError('缺少可核验行或参考表')
        if not actual.columns.is_unique or (reference is not None and not reference.columns.is_unique):
            raise ValueError('列名重复')
        return CHECKS[kind](actual.reset_index(drop=True),reference.reset_index(drop=True)
                            if reference is not None else None,**opts)
    except (KeyError,ValueError,TypeError,OverflowError,IndexError,ArithmeticError) as exc:
        return dict(level='WARN',reason=str(exc)[:180])
