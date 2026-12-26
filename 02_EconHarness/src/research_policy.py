"""Local research checks. No external sources or benchmark-specific answers."""
import re

# id, trigger, scope, strength, guidance
RULES = (
    ('identity',r'企业|公司|证券|面板|panel|firm_id','panel','conditional',
     '逐期核对证券与企业身份。上市资格和历史配对分开检查，不以后期身份补缺。可用 audit_identity。'),
    ('time',r'同比|差分|增长率|滞后|上年|上期|lag|growth','panel','conditional',
     '确认时间频率和所需历史期数，先构造再筛最终样本。自然期变化须同一实体且间隔准确，记录断档。'),
    ('tails',r'连续变量|缩尾|极值|异常值|winsori','analysis','conditional',
     '先检查单位、分母和异常值，再决定保留原值或处理。记录理由、列、参考样本、分组、阈值和原值。保留真实累计收益所需的原始序列。'),
    ('summary',r'描述统计|描述性统计|summary','report','default',
     '正式统计优先核对基准模型实际观测成员。缺失诊断保留分列有效数。可用 audit_common_sample。'),
    ('prediction',r'预测|样本外|forecast','prediction','conditional',
     '核对决策时信息是否可得、历史修订及训练窗口。仅使用当时可见数据估计预处理参数。'),
)


def match(text):
    # Shared protocol examples may mention unrelated methods or frequencies.
    subject=re.split(r'(?m)^## [^\n]*交付协议',text,maxsplit=1)[0].strip() or text
    return {key:dict(scope=scope,level=level,guidance=guide) for key,pattern,scope,level,guide
            in RULES if re.search(pattern,subject,re.I) or
            (key=='tails' and re.search('连续变量预处理',text) and re.search('财务|企业|资产|现金|盈利|利润|杠杆',subject))}


def review(rules,answer,evidence):
    notices=[]
    operations=answer.get('operations')
    operations=operations if isinstance(operations,list) else []
    if 'tails' in rules:
        methods=[x for x in operations if isinstance(x,dict) and x.get('type')=='outliers']
        if not methods and not re.search('缩尾|原值|极值|异常值|winsor|outlier',evidence,re.I):
            notices.append('预处理决策缺少说明。核对是否保留原值及其理由，不自动缩尾。')
        for item in methods:
            if item.get('method')!='raw' and not item.get('columns'):
                notices.append('极值处理缺少适用列，核对实际变换。')
    if 'identity' in rules and isinstance(answer.get('entity_key'),dict):
        if answer['entity_key'].get('type')=='stock_code' and not re.search(
                '企业身份|企业.?ID|公司.?ID|逐年核验|逐年映射',evidence,re.I):
            notices.append('证券代码未见逐期身份核验说明。检查代码复用和身份缺口。')
    if 'summary' in rules and isinstance(answer.get('results'),list):
        for item in answer['results']:
            summary=item.get('summary') if isinstance(item,dict) else None
            if isinstance(summary,dict):
                counts={v['count'] for v in summary.values()
                        if isinstance(v,dict) and type(v.get('count')) is int}
                if len(counts)>1 or (counts and type(item.get('n')) is int and item['n'] not in counts):
                    notices.append('描述统计 N 有差异。核查成员集合并说明是否属于分列缺失诊断。')
    return notices


def _frame(root, source):
    """Controller may pass an already materialized frame, agents only JSON names."""
    from pandas import DataFrame
    from pipeline import fetch
    return source if isinstance(source,DataFrame) else fetch(root,source)


def audit_winsor(root,source,reference,keys,columns,by,lower,upper):
    """按主键独立复核线性分位缩尾。source 原值、reference 处理后具名表；keys、columns、by 均为列名数组，by=[] 为整体；lower、upper 为分位点。不修改数据。"""
    import numpy as np
    import pandas as pd
    import pipeline
    import samples
    if (not isinstance(columns,list) or not columns or not isinstance(by,list)
            or set(columns).intersection(keys+by) or len(columns)!=len(set(columns))
            or not 0<=lower<upper<=1):
        raise ValueError('检查列、分组及分位点范围')
    raw=_frame(root,source)
    final=_frame(root,reference)
    result=samples.compare(raw,final,keys,'fixed')
    if result['level']!='PASS':
        return result
    def align(df):
        return df.assign(**{k:df[k].astype('string') for k in keys}).set_index(keys).sort_index()
    left,right=align(raw),align(final)
    groups=[left[k] if k in left else left.index.get_level_values(k).to_series(index=left.index) for k in by]
    if any(g.isna().any() for g in groups):
        raise ValueError('分组缺失须先确定处理口径')
    audit={}
    for col in columns:
        x=pd.to_numeric(left[col],errors='raise').astype(float)
        y=pd.to_numeric(right[col],errors='raise').astype(float)
        if not np.isfinite(x.dropna()).all() or not np.isfinite(y.dropna()).all():
            raise ValueError('先核对非有限值 '+col)
        def bound(q):
            if not groups:
                return x.quantile(q,interpolation='linear')
            return x.groupby(groups).transform('quantile',q=q,interpolation='linear')
        expected=x.clip(bound(lower),bound(upper))
        errors=int((~np.isclose(expected,y,rtol=1e-10,atol=1e-12,equal_nan=True)).sum())
        audit[col]=dict(errors=errors,missing_changed=int((x.isna()!=y.isna()).sum()),
                        expected_changes=int((x.ne(expected)&x.notna()).sum()))
    return dict(level='FAIL' if any(r['errors'] for r in audit.values()) else 'PASS',
                columns=audit,membership=result['before']['membership_sha256'])


def audit_common_sample(root,source,keys,columns,reference=None):
    """source, keys, columns 为已加载数据集和列名数组。可选 reference 为估计样本数据集名。只诊断缺失、共同成员和差异，不筛改原表。"""
    import pipeline
    import samples
    import numpy as np
    import pandas as pd
    df=_frame(root,source)
    if not isinstance(columns,list) or not columns or len(set(columns))!=len(columns):
        raise ValueError('provide distinct analysis columns')
    _,original=samples.members(df,keys)
    valid=pd.DataFrame({k:np.isfinite(pd.to_numeric(df[k],errors='coerce').astype(float)) for k in columns})
    common=df.loc[valid.all(axis=1)]
    _,stats=samples.members(common,keys)
    diff=samples.compare(common,_frame(root,reference),keys,'fixed') if reference is not None else None
    warn=not samples.clean(original) or not len(common) or (diff and diff['level']!='PASS')
    return dict(level='WARN' if warn else 'PASS',input=original,valid=valid.sum().to_dict(),
                common=stats,excluded=len(df)-len(common),comparison=diff)


def audit_identity(root,source,security,entity,year,periods=1,listed=None,start=None,end=None,
                   reference=None,reference_keys=None):
    """已加载年度身份表 source，证券列 security、企业列 entity、年份或年末日期列 year。periods 为自然年间隔，0 仅查当期。可选上市日列 listed、目标起止年 start/end。可指定待核样本 reference 和 reference_keys=[证券代码列,年份列]。分项可重叠，不删行。"""
    import pandas as pd
    import pipeline
    import samples
    if type(periods) is not int or periods<0 or len({security,entity,year})!=3:
        raise ValueError('distinct columns and nonnegative integer periods required')
    df=_frame(root,source)
    code=df[security].astype('string').str.strip().replace('',pd.NA)
    firm=df[entity].astype('string').str.strip().replace('',pd.NA)
    raw=df[year].astype('string').str.strip().str.replace(
        r'^(\d{4})[-/]12[-/]31(?: 00:00:00)?$',r'\1',regex=True)
    years=pd.to_numeric(raw,errors='coerce')
    valid=years.between(1000,9999) & years.mod(1).eq(0)
    valid=valid.fillna(False)
    t=pd.DataFrame(dict(code=code,firm=firm,year=years.where(valid).astype('Int64')))
    usable=t.code.notna() & valid
    duplicates=t.duplicated(['code','year'],keep=False)
    ambiguous=usable & duplicates
    known=t.loc[usable & ~duplicates & t.firm.notna()]
    _,stats=samples.members(known,['code','year','firm'])
    target=valid.copy()
    if start is not None:
        target &= years.ge(start)
    if end is not None:
        target &= years.le(end)
    if not target.any():
        raise ValueError('no valid observations in target period')
    selected=target.copy()
    audit={}
    if reference is not None:
        if not isinstance(reference_keys,list) or len(reference_keys)!=2:
            raise ValueError('provide reference_keys=[security, year]')
        ref=_frame(root,reference)
        _,member=samples.members(ref,reference_keys)
        if not samples.clean(member) or not len(ref):
            raise ValueError('待核样本须非空且证券年度键唯一完整')
        ids=ref[reference_keys[0]].astype('string').str.strip()
        dates=pd.to_numeric(ref[reference_keys[1]],errors='raise')
        if not dates.between(1000,9999).all() or not dates.mod(1).eq(0).all():
            raise ValueError('待核样本年份须为四位整数')
        wanted=pd.MultiIndex.from_arrays([ids,dates.astype(int)])
        if not wanted.is_unique:
            raise ValueError('标准化后证券年度键重复')
        selected &= pd.MultiIndex.from_frame(t[['code','year']]).isin(wanted)
        audit['reference']=member
    current=known.loc[selected.loc[known.index]]
    previous=known.rename(columns={'firm':'prior'}).copy()
    previous['year']+=periods
    pairs=current.merge(previous,on=['code','year'],how='left',validate='1:1')
    same=pairs.prior.eq(pairs.firm).fillna(False)
    other=known[['firm','year']].drop_duplicates()
    other['year']+=periods
    alt=pairs.loc[pairs.prior.isna(),['firm','year']].merge(other,on=['firm','year'])
    counts=dict(invalid_year_in_source=int((~valid).sum()),missing_code=int((selected & code.isna()).sum()),
                missing_entity=int((selected & firm.isna()).sum()),duplicate_key_rows=int((selected & ambiguous).sum()),
                unavailable_history=int(pairs.prior.isna().sum()),
                possible_code_change=len(alt),
                identity_change=int((pairs.prior.notna() & ~same).sum()))
    if reference is not None:
        counts['unverified_current']=len(ref)-len(current)
    if listed:
        dates=pd.to_datetime(df[listed].astype('string'),errors='coerce')
        counts.update(unknown_listing=int((selected & dates.isna()).sum()),
                      not_yet_listed=int((selected & dates.dt.year.gt(years)).sum()))
    return dict(level='WARN' if any(counts.values()) else 'PASS',target_rows=int(selected.sum()),**audit,
                same_entity_pairs=int(same.sum()),mapping=stats,counts=counts,
                instruction='异常按项复核，断档、代码变更和上市资格分开判断。缺少记录不代表未上市。')
