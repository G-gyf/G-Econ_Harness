"""Statistical transforms shared by the controller and standalone recipes."""

def _statistics(table,method,columns,by,options):
    import pandas as pd
    import numpy as np
    import math
    if not isinstance(columns,list) or not columns or not isinstance(by,list):
        raise ValueError('columns must be nonempty list; by must be list')
    if len(set(columns+by))!=len(columns+by):
        raise ValueError('duplicate or overlapping fields')
    data=table.reset_index(drop=True)
    if data[by].isna().any().any():
        raise ValueError('resolve missing grouping keys first')
    x=data[columns].apply(pd.to_numeric,errors='raise').astype(float)
    if np.isinf(x.to_numpy()).any():
        raise ValueError('nonfinite input')
    def prob(p):
        if type(p) not in (int,float) or not 0<=p<=1:
            raise ValueError('probability must be in [0,1]')
        return p
    def point(v,p):
        return finite(v.quantile(p,interpolation='linear')) if v.notna().any() else None
    def finite(v):
        if pd.isna(v):
            return None
        if not math.isfinite(v):
            raise ValueError('nonfinite result')
        return float(v)
    metrics=['n','missing','mean','sd','min','p25','median','p75','max']
    o=options
    if method in ('winsorize','trim'):
        if not prob(o['lower'])<prob(o['upper']):
            raise ValueError('lower must be below upper')
    elif method in ('group_statistics','describe_table','standardize'):
        selected=o.get('metrics',metrics)
        if not isinstance(selected,list) or not selected or len(set(selected))!=len(selected) or not set(selected)<=set(metrics):
            raise ValueError('invalid metrics')
        if type(o['ddof'])!=int or o['ddof'] not in (0,1):
            raise ValueError('ddof must be 0 or 1')
    elif method=='quantile':
        ps=o['probabilities']
        if not isinstance(ps,list) or not ps or len(set(map(prob,ps)))!=len(ps):
            raise ValueError('provide distinct probabilities')
    elif method=='correlation':
        if o['kind'] not in ('pearson','spearman') or o['missing'] not in ('pairwise','listwise'):
            raise ValueError('choose correlation and missing policy')
    elif method=='rank_group':
        n=o['groups']
        if type(n)!=int or not 2<=n<=100 or o['ties'] not in ('lower','upper'):
            raise ValueError('groups 2..100, ties lower/upper')
        if o['rank'] not in ('min','max','average','dense'):
            raise ValueError('choose rank method')
        if not o['variable'] or any(o['variable']+s in data for s in ('_rank','_group')):
            raise ValueError('rank output collision')
    else:
        raise ValueError('unknown method')
    if set(by)&set(metrics+['field','field_y','probability','value','correlation']):
        raise ValueError('grouping name conflicts with result field')
    groups=data.groupby(by,observed=True,sort=True).indices if by else {():data.index}
    out=data.copy()
    if method in ('winsorize','standardize'):
        out[columns]=x
    if method=='rank_group':
        prefix=o['variable']
        out[prefix+'_rank']=np.nan
        out[prefix+'_group']=pd.Series(pd.NA,index=data.index,dtype='Int64')
    changed=pd.Series(False,index=data.index)
    records=[]
    audit=[]
    for key,idx in groups.items():
        keys=key if isinstance(key,tuple) else (key,)
        meta={k:(v.item() if isinstance(v,np.generic) else v) for k,v in zip(by,keys)}
        block=x.loc[idx]
        if method=='correlation':
            if o['missing']=='listwise':
                block=block.dropna()
            for c in columns:
                for d in columns:
                    valid=block[c].notna() & block[d].notna()
                    a,b=block.loc[valid,c],block.loc[valid,d]
                    if o['kind']=='spearman':
                        a,b=a.rank(),b.rank()
                    coeff=finite(a.corr(b)) if a.nunique()>1 and b.nunique()>1 else None
                    records.append(dict(meta,field=c,field_y=d,n=len(a),correlation=coeff))
            continue
        for c in columns:
            v=block[c]
            z=v.dropna()
            rec=dict(meta,field=c)
            if method in ('winsorize','trim'):
                lo,hi=point(v,o['lower']),point(v,o['upper'])
                flags=(v<lo)|(v>hi) if len(z) else v.notna()
                changed.loc[v.index[flags]]=True
                if method=='winsorize' and len(z):
                    out.loc[v.index,c]=v.clip(lo,hi)
                audit.append(dict(rec,lower=lo,upper=hi,affected=int(flags.sum()),valid=len(z)))
            elif method=='standardize':
                mean=finite(z.mean()) if len(z) else None
                sd=finite(z.std(ddof=o['ddof'])) if len(z)>o['ddof'] else None
                scores=(v-mean)/sd if sd and z.nunique()>1 else v*float('nan')
                out.loc[v.index,c]=scores
                changed.loc[v.index[v.notna() & v.ne(scores)]]=True
                audit.append(dict(rec,valid=len(z),mean=mean,sd=sd,undefined=int(scores.isna().sum()-v.isna().sum())))
            elif method=='rank_group':
                cuts=[point(v,i/n) for i in range(1,n)]
                if len(z):
                    out.loc[z.index,prefix+'_rank']=z.rank(method=o['rank'])
                    side='left' if o['ties']=='lower' else 'right'
                    out.loc[z.index,prefix+'_group']=1+np.searchsorted(cuts,z.to_numpy(),side=side)
                audit.append(dict(rec,cuts=cuts,valid=len(z)))
            elif method=='quantile':
                for p in ps:
                    records.append(dict(rec,probability=p,value=point(v,p),n=len(z)))
            else:
                vals=dict(n=lambda:len(z),missing=lambda:len(v)-len(z),mean=lambda:finite(z.mean()),
                    sd=lambda:finite(z.std(ddof=o['ddof'])) if len(z)>o['ddof'] else None,
                    min=lambda:finite(z.min()),p25=lambda:point(v,.25),median=lambda:point(v,.5),
                    p75=lambda:point(v,.75),max=lambda:finite(z.max()))
                records.append(dict(rec,**{m:vals[m]() for m in selected}))
    if method=='trim':
        out=out.loc[~changed].reset_index(drop=True)
    elif method not in ('winsorize','standardize','rank_group'):
        if not records:
            raise ValueError('no groups')
        out=pd.DataFrame(records)
        for metric in set(out.columns)-set(by)-{'field','field_y','n','missing'}:
            out[metric]=out[metric].astype(float)
    return out,dict(before=len(data),group_count=len(groups),affected_rows=int(changed.sum()),boundaries=audit)

