"""Independent of submission code. Refit using submitted sample, never execute submitted Python."""
import market27
import pandas as pd
import numpy as np
from tasks30 import tasks
import gold_v2 as g8,gold16 as g16,gold30 as g30
from reference import process,fit
from scipy.stats import chi2
from functools import lru_cache
import statsmodels.api as sm
MARKET={7,8,15,16,23,24,30}
@lru_cache(None)
def source(n):
    k=f'T{n:02}'
    if n<9:x,v=g8.monthly(k)
    elif n<17:
        x,v=g16.monthly(n)
        x=x.reset_index()
    else:return g30.gold(n,'raw')
    return x,dict(zip(tasks[k][4],v))

def calc(n,t):
    k=f'T{n:02}'
    fields=tasks[k][4]
    z=t.copy()
    derived={}
    def column(c,value):
        z[c]=value
        derived[c]=z[c].to_numpy()
    if n in MARKET:
        if n in (7,23):
            if n==7:s=z.sort_values('month').slope.to_numpy();pairs=z.n.sum()
            else:
                z['alpha']=z['alpha'].astype(float)
                for month,g in z.groupby('month'):
                    X=np.column_stack([np.ones(len(g)),g.beta])
                    a,b=np.linalg.lstsq(X,g.ret,rcond=None)[0]
                    z.loc[g.index,['alpha','slope']]=[a,b]
                for c in ['alpha','slope']:column(c,z[c])
                s=z.groupby('month').slope.first().to_numpy()
                pairs=len(z)
            u=s-s.mean()
            se=s.std(ddof=1)/np.sqrt(len(s)) if n==7 else np.sqrt(u@u+2*sum((1-j/4)*(u[j:]@u[:-j]) for j in (1,2,3)))/len(s)
            v=[len(s),pairs,*([s[0],s[-1]] if n==23 else []),s.mean(),se,s.mean()/se]
        if n in (8,16):
            if n==8:column('forecast',z.alpha+z.phi*z.month.map(dict({'2023-01':market27.first_lag() if market27.active(8) else g16.market().loc[lambda q:q.Trdmnt=='2022-12'].Mretwd.mean()},**dict(zip((pd.PeriodIndex(z.month,freq='M')+1).astype(str),z.actual)))))
            else:column('order',np.argmin(z[['bic1','bic2','bic3']].values,axis=1)+1)
            a=z.sort_values('month')
            rmse=lambda c:np.sqrt(np.mean((a[c]-a.actual)**2))
            v=[len(a),a.forecast.iloc[0],a.forecast.iloc[-1],rmse('forecast'),abs(a.forecast-a.actual).mean()] if n==8 else [len(a),*[(a.order==j).sum() for j in (1,2,3)],rmse('forecast'),rmse('ar1'),a.forecast.iloc[-1]]
        if n==15:
            by=['month','bucket']
            column('weight',z.cap/z.groupby(by).cap.transform('sum'))
            y=z.assign(w=z.weight*z.ret).groupby(by).agg(ew=('ret','mean'),vw=('w','sum')).unstack()
            for c in ['ew','vw']:column(c,z.month.map(y[c][1]-y[c][3]))
            h=z.groupby('month')[['ew','vw']].first()
            v=[len(h),len(z),h.ew.mean(),h.vw.mean(),h.ew.iloc[0],h.vw.iloc[-1]]
        if n==24:
            X=np.c_[np.ones(len(z)),z.lag1];Z=np.c_[X,z.lag2];y=z.ret.to_numpy()
            D=Z.T@X;B=Z.T@y
            one=np.linalg.lstsq(D,B,rcond=None)[0]
            G=Z*(y-X@one)[:,None];W=np.linalg.inv(G.T@G/len(z))
            for j in range(3):column('g'+str(j),G[:,j])
            two=np.linalg.solve(D.T@W@D,D.T@W@B)
            column('resid',y-X@two)
            q=Z.T@z.resid.values;j=q@W@q/len(z)
            v=[*one,*W[np.triu_indices(3)],*two,j,1,chi2.sf(j,1)]
        if n==30:
            column('ar',z.ret-z.alpha-z.beta*z.market)
            for c,j in [('car1',1),('car3',3)]:column(c,z.ar.where(z.offset.abs()<=j,0).groupby(z.stock).transform('sum'))
            y=z[z.offset==0]
            v=[int(y.date.iloc[0].replace('-','')),len(y),y.car1.mean(),y.car3.mean(),y.ar.mean(),(y.car1>0).sum(),(y.car3>0).sum()]
        return dict(zip(fields,v)),derived
    if n==1:
        x=z.set_index(['firm_id','year'])[['roa','lev','size']]
        return dict(**fit(x),summary=x.describe().to_dict()),{}
    if n==4:column('post',(z.year==2020).astype(int))
    if n==20:column('control',((z.cohort==0)|(z.cohort>z.year)).astype(int))
    if n==22:column('censored',z.recorded.eq(0).astype(int))
    if n==25:column('common',z.volatility.notna().astype(int))
    if n==28:
        column('clean',(z.year<2022).astype(int))
        column('post',(z.year>=2020).astype(int))
        column('contaminated',(1-z.clean)*z.treated)
    keys=['firm_id'] if n in (5,13) else ['firm_id','year']
    x=z.set_index(keys)
    if n in (21,29):
        original='000027'
        if original not in set(z.firm_id):
            original=g30.panel(False).query("Stkcd=='000027'").index[0][0]
        if original not in set(z.firm_id):raise ValueError('原处理对象未识别')
        x=x[['cash']].sort_index()
        v=g30.synthetic(n,x,original)
        y=x.reindex(z.set_index(keys).index)
    elif n<=6:
        y,v=g8.estimate_table(k,x)
    elif n<=14:
        y,v=g16.estimate_table(n,x)
    else:
        y,v=g30.estimate_table(n,x)
    cols={5:'p match_id',6:'p',9:'square',11:'fitted resid',13:'p keep match_id uses',14:'p me change',17:'interaction',18:'interaction',19:'fitted resid',21:'treated weight synthetic gap',22:'latent observed marginal',26:'resid',27:'fit_lev fit_growth',29:'synthetic pre post ratio eligible pool original_weight'}
    for c in cols.get(n,'').split():derived[c]=y[c].to_numpy()
    if len(fields)!=len(v):raise ValueError("复算字段数量不符")
    return dict(zip(fields,v)),derived

