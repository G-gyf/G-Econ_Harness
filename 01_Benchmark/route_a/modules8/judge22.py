"""Course8 v2.2. Existing conditional engine is preserved for paired comparisons."""
from judge_v2 import score as conditional,load,band,first,keymap
from gold_v2 import values,inputs
from reference import fit,process
from gold16 import gold
from tasks16 import NEW
import numpy as np,pandas as pd,json,math
from pathlib import Path

def score(k,p):
    p=Path(p)
    b=conditional(k,p)
    b['version']='course8-v2.2'
    n=int(k[1:])
    if n in (7,8,15,16) or b.get('status')!='draft':return b
    pts=b['points'];note=b['notes'];w=note['method']
    a=load(p/'answer.json')
    r=first(a,'results')
    if n==1:
        y=inputs(k,'end',True,*note['source'])
        main=fit(process(y,'linear01'))
        weights={'beta':5,'se':5,'r2':2,'significant':2}
    elif n<7:
        main=values(k,'na' if n==6 else 'end','linear01',True,*note['source'])[1]
        weights={c:pts['结果.'+c][0] for c in main}
        x=values(k,note['definition'],w,True,*note['source'])[0]
        keys=['firm_id'] if n==5 else ['firm_id','year'];x=x.set_index(keys)
    else:
        x=gold(n,w)[0];keys=NEW[k][2]
        main=dict(zip(NEW[k][4],gold(n,'linear01')[1]))
        weights={c:pts['结果.'+c][0] for c in main}
    if not r and isinstance(a.get('results'),dict):r=a['results']
    if not r and isinstance(a.get('results'),list) and len(a['results'])==len(weights):r=dict(zip(weights,a['results']))
    change={}
    def remove(c):return pts.pop(c)[1]
    old=sum(remove('缩尾'+c) for c in ['决策','方法','执行'])
    pts['缩尾决策']=[3,3 if old>0 else 0]
    change['缩尾']=pts['缩尾决策'][1]-old
    change['派生明细']=0
    if n in (5,6,11,13,14):
        t=pd.read_csv(p/'evidence.csv',dtype=str,keep_default_na=False)
        if 'year' in keys:t.year=t.year.astype(int)
        keymap(t,k,a,p,{})
        t=t.set_index(keys).reindex(x.index)
        for c in ['p','fitted','resid','me','change']:
            if c not in x or c not in t:continue
            label='明细.'+c
            wt,v=pts[label]
            z=pd.to_numeric(t[c],errors='coerce')
            val=wt*np.mean([band(float(i),float(j)) if np.isfinite(i) else 0 for i,j in zip(z,x[c])])
            pts[label]=[wt,float(val)];change['派生明细']+=val-v
    scale=sum(weights.values())
    # T01 has a 14-point regression block, so 21 after redistribution.
    own=12 if n!=1 else 21*12/37
    primary=scale+7-own
    oldres=0
    for c,weight in weights.items():
        key=('显著性' if c=='significant' else c) if n==1 else '结果.'+c
        prev=remove(key);oldres+=prev
        v=r.get(c);target=main[c]
        if isinstance(v,str):
            try:v=json.loads(v)
            except ValueError:pass
        if type(target)==float:ratio=band(v,target,c=='r2') if type(v) in (int,float) and math.isfinite(v) else 0
        else:ratio=type(target)==type(v) and target==v
        pts['条件.'+c]=[weight*own/scale,prev*own/scale]
        pts['主口径.'+c]=[weight*primary/scale,weight*primary/scale*ratio]
    assert abs(sum(m for m,v in pts.values())-90)<1e-6
    new=sum(v for m,v in pts.values())
    change['结果权重']=7*oldres/scale
    change['主口径']=sum(v for c,(m,v) in pts.items() if c.startswith('主口径.'))-primary*oldres/scale
    note.update(delta=change,primary=main,conditional_score=b['subtotal'])
    b['subtotal']=round(new,6)
    return b
