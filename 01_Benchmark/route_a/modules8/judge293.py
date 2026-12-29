"""Course8 v2.9.3. Source exceptions remain local to a single provisional pass."""
from pathlib import Path
import json,hashlib
BANK=Path(__file__).resolve().parent
BASE=BANK.parents[2]
VERSION='course8-v2.9.3'
import judge292,judge30
import pandas as pd
import numpy as np

def read(p):
    return json.loads(p.read_text('utf-8-sig'))

def references():
    course=BASE/'01_Benchmark/课程内容库/知识库/01_逐堂纪要/L01_教师研究判断汇总.md'
    page=BASE/'06_EconLiterature/local/pages/00054392de0fa2c6.json'
    items=[(course,'J05/J19',course.read_text('utf8'),['J05','already-treated','J19']),
           (page,'p5',read(page)['pages'][4],['双重差分','模型设定'])]
    if not all(all(w in text for w in words) for _,_,text,words in items):
        raise ValueError('核查来源变动')
    verified=['842893cafdd4258f0e473b7d60366746d24148217e6008abe2a6a604e0b99ff4',
              '02eb9bfc657ff761e8dceb94731dac77b555d1f95553358d7bf70b772e7c026c']
    sources=[(str(p.relative_to(BASE)),loc,hashlib.sha256(p.read_bytes()).hexdigest()) for p,loc,_,_ in items]
    if [s[2] for s in sources]!=verified:raise ValueError('课程或文献版本已变，需重新审定适用范围')
    return sources

def did_check(folder,a):
    # Independently construct group-time comparisons, not a test of causal identification.
    refs=references()
    if a['entity_key']['type']!='stock_code' or a['models'][0]['estimator']!='group_time_att':
        return dict(status='unverified',sources=refs)
    out=[r['method'] for r in a['operations'] if r.get('type')=='outliers']
    if out!=['raw']:return dict(status='unverified',sources=refs)
    h=pd.read_csv(BANK/'private/batch30/history.csv',dtype={'Stkcd':str,'firm_id':str})
    h=h[h.listed & h.year.between(2018,2025)].copy()
    h=h[h.groupby('firm_id').year.transform('nunique')==8]
    if h.duplicated(['Stkcd','year']).any() or h.groupby('firm_id').Stkcd.nunique().max()!=1:
        raise ValueError('身份变化需另核')
    base=h[h.year==2018].copy()
    base['ratio']=base.fixed/base.assets
    if base.ratio.duplicated().any():raise ValueError('存在并列，须核对企业ID排序')
    groups=np.array_split(base.sort_values('ratio').Stkcd.to_numpy(),3)
    cohort={i:g for group,g in zip(groups,[2021,2023,0]) for i in group}
    h['cohort']=h.Stkcd.map(cohort)
    h['cash']=h.money/h.assets
    h['control']=((h.cohort==0)|(h.year<h.cohort)).astype(int)
    z=pd.read_csv(folder/'evidence.csv',dtype={'firm_id':str}).set_index(['firm_id','year'],verify_integrity=True)
    ref=h.set_index(['Stkcd','year']).sort_index()
    z.index.names=ref.index.names
    checks={'membership':z.sort_index().index.equals(ref.index)}
    for c in ['cash','cohort','control']:
        checks[c]=bool(np.allclose(z[c].reindex(ref.index),ref[c],rtol=1e-7,atol=1e-10))
    panel=h.pivot(index='Stkcd',columns='year',values='cash')
    effects={}
    for group,g in zip(groups[:2],[2021,2023]):
        for y in range(g,2026):
            controls=[i for i,k in cohort.items() if not k or k>y]
            delta=panel[y]-panel[g-1]
            effects[f'att_{g}_{y}']=delta.loc[group].mean()-delta.loc[controls].mean()
    weights=[len(groups[0])]*5+[len(groups[1])]*3
    effects.update(pooled=np.average(list(effects.values()),weights=weights),
                   controls21=len(groups[1])+len(groups[2]),controls23=len(groups[2]),
                   treated_years=sum(weights),share21=sum(weights[:5])/sum(weights))
    for k,v in effects.items():
        actual=a['results'][0].get(k)
        checks[k]=type(actual) in (float,int) and bool(np.isclose(actual,v,rtol=1e-7,atol=1e-10))
    return dict(status='consistent_on_instance' if all(checks.values()) else 'different',
                tests=checks,sources=refs,method='https://bcallaway11.github.io/did/reference/att_gt.html')

def classify(a,extra,audit,partial):
    """Adjudicate only the observable scoring dimensions. No broad method waiver."""
    if partial.get('status')!='draft' or partial.get('pending'):return 'pending'
    if audit.get('status')!='consistent_on_instance':return 'pending'
    if len(a['models'])!=1 or len(a['results'])!=1:return 'pending'
    import re
    detail=str(a['models'][0].get('detail',''))
    if not all(re.search(p,detail) for p in ('无协变量','处理前一年','尚未处理','处理企业年加权')):
        return 'pending'
    if re.search('仅从未处理|已处理组作对照|等权|TWFE',detail,re.I):return 'pending'
    if len(extra)!=1 or extra[0]['file']!='FS_Comscfd.xlsx':return 'pending'
    if set(extra[0]['fields'])!={'Stkcd','Accper','Typrep','C001000000'}:return 'pending'
    by_file={r['file']:set(r['fields']) for r in a['sources']}
    if not {'Stkcd','Accper','Typrep','A001000000','A001101000','A001212000'}<=by_file.get('FS_Combas.xlsx',set()):
        return 'pending'
    if not {'股票代码','首次上市日期'}<=by_file.get('上市公司基本信息.xlsx',set()):return 'pending'
    return 'computable_with_original_deductions'

def score(k,folder,*,legacy_market=False):
    folder=Path(folder)
    def grade():
        result=judge292.score(k,folder,legacy_market=legacy_market)
        if result.get('version')!=judge292.VERSION or result.get('task_id')!=k:
            raise ValueError('底层评分版本或题号异常')
        return dict(result,version=VERSION)
    b=grade()
    if b.get('pending')!=['其他来源需核对']:return b
    try:
        a=read(folder/'answer.json')
        n=int(k[1:])
        if not 17<=n<=29 or n in judge30.MARKET:return b
        src=a['sources']
        if len({r['file'] for r in src})!=len(src):return b
        known=set(judge30.required(n))|set(judge30.required(n,True))
        extra=[r for r in src if r['file'] not in known]
        if not extra or any(p.is_symlink() for p in folder.iterdir()):return b
        token=judge30.provisional_source.set((k,folder.resolve()))
        try:
            partial=grade()
        finally:
            judge30.provisional_source.reset(token)
        audit=dict(status='unverified')
        if n==20:
            try:audit=did_check(folder,a)
            except (ValueError,KeyError,OSError,IndexError,TypeError) as exc:audit['reason']=str(exc)
        ruling=classify(a,extra,audit,partial)
        if ruling=='computable_with_original_deductions':
            return dict(partial,original=b,extra=extra,verification=audit,ruling=ruling,
                        limitations=['仅本样本数值与分组得到验证，不认可额外筛选为通用等价方法。保留来源、方法和主口径扣分。'])
        return dict(b,extra=extra,verification=audit,provisional=partial,ruling='pending')
    except (ValueError,KeyError,IndexError,TypeError,AttributeError) as exc:
        return dict(b,detail=str(exc)[:180])
