from grade import *
from gold_v2 import inputs
def ols(folder,a,table,options):
    v={r['name']:r for r in a['variables']}
    o={r['type']:r for r in a['operations']}
    d=v['roa']['definition']
    w=o.get('outliers',{'method':'raw','columns':[]})
    method=w['method']
    if d not in ['end','average'] or method not in ['order01','order005','linear01','year_linear01','raw'] or a['models'][0]['cov']!='firm_cr1':
        return {'status':'uncovered','total':None}
    source={r['file']:set(r['fields']) for r in a['sources']}
    required={'FS_Combas.xlsx':{'Stkcd','Accper','Typrep','A001000000','A002000000'},
              'FS_Comins.xlsx':{'Stkcd','Accper','Typrep','B002000000'},
              '上市公司基本信息.xlsx':{'股票代码','统计截止日期','上市公司ID'}}
    if options[1]:
        required.pop('FS_Comins.xlsx')
        required['FI_T5.xlsx']={'F050201B' if d=='end' else 'F050203B'}
    if options[2]:
        required['FS_Combas.xlsx'].remove('A002000000')
        required['FI_T1.xlsx']={'F011201A'}
    for key in required:source.setdefault(key,set())
    x=inputs("T01",d,*options); y=process(x,method)
    t=table.set_index(K,verify_integrity=True)
    b=t[['before_'+k for k in C]].copy()
    b.columns=C
    t=t[C]
    if t.empty or not np.isfinite(t.to_numpy()).all() or not np.isfinite(b.to_numpy()).all():raise ValueError('非有限数')
    u=pd.read_csv(folder/'unmatched.csv',dtype={'Stkcd':str}).set_index(['Stkcd','year'],verify_integrity=True)
    h=pd.read_csv(D/'history.csv',dtype={'Stkcd':str,'firm_id':str})
    uid=set(h[h.firm_id.isna()].set_index(['Stkcd','year']).index)
    diag=json.loads((D/'diagnostics.json').read_text())
    findings={r['type']:r['count'] for r in a['findings']}
    s=a['samples'][0]
    r=a['results'][0]
    p={}
    def add(name,maxi,ratio):
        p[name]=[maxi,float(ratio)*maxi]
    def match(t1,t2):
        return np.isclose(t1.reindex(t2.index),t2,rtol=1e-6,atol=1e-9)
    add('来源',3,sum(bool(source[key]) for key in required)/len(required))
    add('字段',3,sum((required[k]<=source[k] or (k.startswith('上市') and {'股票代码','统计截止日期'}<=source[k])) for k in required)/len(required))
    add('读取',2,(s['balance']==diag['FS_Combas'])/2+(s['income']==diag['FS_Comins'])/2)
    add('配对数量',3,s['joined']==diag['joined'])
    add('匹配关系',3,o['join']['relation']=='1:1' and set(o['join']['keys'])=={'Stkcd','Accper'})
    add('身份覆盖',3,s['valid']==diag['valid'] and s['firms']==t.index.get_level_values(0).nunique()==diag['firms'])
    add('自然年',3,o['lag']['unit']=='calendar_year' and o['lag']['by'] in ('firm_id','Stkcd',['Stkcd','year']) and all(v[k]['lag']==l for k,l in zip(C,[0,1,1])))
    add('样本成员',3,f1(set(t.index),set(x.index)) if s['n']==len(t) else 0)
    for j,(k,definition) in enumerate(zip(C,[d,'debt_assets','ln_assets'])):
        method_credit=.5 if k=='roa' and d=='average' else 1
        correct=match(b,x)[:,j].mean()
        add(k+'方法',2,method_credit if v[k]['definition']==definition and correct>0 else 0)
        add(k+'执行',3,correct)
    add('原始财务缺失',2,findings['missing_financial']==sum(diag['missing'][k] for k in ['debt','assets','profit']))
    add('身份缺口',3,f1(set(u.index),uid) if findings['identity_unmatched']==len(u) else 0)
    add('缺前期',2,findings['no_prior']==diag['without_previous'])
    add('无虚构键',3,len(set(t.index)-set(x.index))==0 and len(t)==len(x))
    own=process(b,method)
    changed=~match(b,own)
    ok=match(t,own)
    # Check actual tail replacement in both directions for each column.
    delta=own.to_numpy()-b.to_numpy()
    evidence=all((ok[:,j] & changed[:,j] & (delta[:,j]*side>0)).any()
                 for j in range(len(C)) for side in (-1,1))
    add('缩尾决策',5,evidence)
    from tail_evidence import record
    record(changed,ok,evidence)
    method_ratio={'order01':1,'linear01':1,'order005':.5,'year_linear01':.5,'raw':0}
    add('缩尾方法',2,method_ratio[method] if evidence and set(w['columns'])==set(C) else 0)
    add('缩尾执行',3,ok[changed].mean()*ok.mean() if evidence else 0)
    sm=summary(t)
    gold=summary(y)
    add('统计覆盖',3,all(r['summary'][k]['count']==len(t) for k in C))
    add('统计值',5,np.mean([close(r['summary'][k][key],val) and close(r['summary'][k][key],gold[k][key]) for k in C for key,val in sm[k].items()]))
    model=a['models'][0]
    add('模型',4,model==dict(estimator='pooled_ols',intercept=True,y='roa',x=['lev','size'],fe=[],cov='firm_cr1'))
    if np.linalg.matrix_rank(np.c_[np.ones(len(t)),t.lev,t['size']])<3 or t.index.get_level_values(0).nunique()<2:raise ValueError('无法估计')
    f=fit(t)
    g=fit(y)
    for key,wt in [('beta',5),('se',5),('r2',2)]:
        add(key,wt,band(r[key],g[key],key=='r2'))
    add('显著性',2,r['significant'] is f['significant'] is g['significant'] and all(close(r[k],f[k]) for k in ['beta','se']))
    add('样本一致',3,r['n']==s['n']==f['n'] and r['firms']==s['firms']==f['firms'])
    add('结果一致',3,all(close(r[k],f[k]) for k in ['beta','se','r2']) and ok.all())
    maximum=sum(m for m,v in p.values())
    assert maximum==90
    return dict(status='draft',reference=[d,method],points=p,subtotal=round(sum(v for m,v in p.values()),6),
                maximum=maximum,reproduction='not_run',total=None)
