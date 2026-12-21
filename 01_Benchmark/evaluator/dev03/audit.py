"""Independent DEV03 structured-field audit. Reads the key only after recomputation."""
from pathlib import Path
import sys,json,zipfile,hashlib,math
from lxml import etree
import pandas as pd
import numpy as np
p=Path(__file__).resolve().parent
base=p.parents[1]/'benchmark/DEV03'
files={}
def sheet(marker,cols):
    txt,=[t for t in (base/'shared').glob('*.txt') if marker in t.read_text('utf8')]
    path=txt.with_suffix('.xlsx')
    files[marker]=path.name
    data=[]
    with zipfile.ZipFile(path) as z,z.open('xl/worksheets/sheet1.xml') as fp:
        for j,(_,row) in enumerate(etree.iterparse(fp,events=('end',),tag='{*}row')):
            if j==0:
                header=[''.join(c.itertext()).strip() for c in row]
                indices=[header.index(k) for k in cols]
            elif j>=3:
                assert len(row)==len(header)
                data.append([''.join(row[i].itertext()).strip() for i in indices])
            row.clear()
    return pd.DataFrame(data,columns=cols)
keys=['Stkcd','Accper']
basic=['股票代码','统计截止日期']
def fin(marker,*cols):
    t=sheet(marker,keys+['Typrep',*cols])
    for k in cols:t[k]=pd.to_numeric(t[k])
    return t
raw=fin('A001000000','A001000000','A002000000','A001107000','IfCorrect','A003000000')
def year(t):
    return t[(t.Typrep=='A') & t.Accper.str.endswith('12-31') & t.Accper.between('2015','2026')].set_index(keys,verify_integrity=True)
b=year(raw)
i=year(fin('B002000000','B002000000','B002000101'))
f=year(fin('C001000000','C001000000'))
files['EstablishDate']='上市公司基本信息.xlsx'
s=pd.read_excel(base/'shared'/files['EstablishDate'],dtype=str,keep_default_na=False)[basic+['公司成立日期','首次上市日期','上市公司ID']]
s=s[s['统计截止日期'].str.endswith('12-31') & s['统计截止日期'].between('2015','2026')].set_index(basic,verify_integrity=True).rename_axis(keys)
a,l,n,o=b.A001000000,b.A002000000,i.B002000000,f.C001000000
ans={}
def q(num,**kw):ans[f'Q{num:02}']=kw
def yrs(t):return sorted({int(x[:4]) for x in t.index.get_level_values(1)})
wide=a.unstack()
mask=wide.notna()
assert a.notna().all() and wide.shape[1]==11
complete=wide.dropna().index
q(1,basic=files['EstablishDate'],balance=files['A001000000'],income=files['B002000000'],cash=files['C001000000'])
q(2,file=files['A001000000'],numerator=l.name,denominator=a.name,keys=keys)
q(3,age='derive',profit='derive',market='missing',age_field=s.columns[0])
q(4,balance=yrs(b),income=yrs(i),cash=yrs(f))
q(5,firms=len(wide),pairs=len(a),complete_codes=list(complete),gaps=wide.isna().sum().sum())
prev=raw[(raw.Typrep=='A') & raw.Accper.eq('2014-12-31')].set_index('Stkcd',verify_integrity=True).A001000000
start=wide.iloc[:,0].dropna().index
ok=start.intersection(prev[prev>0].index)
q(6,prior_year=2014,eligible=list(ok),blocked=list(start.difference(ok)))
q(7,close=False,turnover=False)
q(8,established=s.columns[0],listed=s.columns[1])
q(9,net=n.name,parent=i.B002000101.name,different=((n-i.B002000101).abs()>1).sum())
q(10,period=keys[1],known=False)
q(11,income=keys,basic=basic)
q(12,available=False,zero=False)
t=raw[raw.Accper.between('2015','2026')]
d=t[t.Accper.str.endswith('12-31')]
q(13,rows=len(t),firms=t.Stkcd.nunique(),leading=t.loc[t.Stkcd.str.startswith('0'),'Stkcd'].nunique())
q(14,before=len(d),after=len(b),excluded=(d.Typrep!='A').sum())
q(15,duplicated=(d.groupby(keys).size()>1).sum(),remaining=b.index.duplicated().sum())
dates=pd.to_datetime(t.loc[t.Typrep=='A','Accper'])
m=dates[dates.dt.is_quarter_end].dt.month.value_counts()
q(16,mar=m[3],jun=m[6],sep=m[9],dec=m[12],other=(~dates.dt.is_quarter_end).sum())
q(17,blanks=[v.isna().sum() for v in [a,n,o]],zeros=[v.eq(0).sum() for v in [a,n,o]])
q(18,rows=len(s),blank=s['公司成立日期'].eq('').sum())
inside=wide.ffill(axis=1).notna() & wide.bfill(axis=1).notna() & ~mask
q(19,gaps=inside.sum().sum(),firms=inside.any(axis=1).sum())
q(20,histogram=mask.sum(axis=1).value_counts().reindex(range(1,12),fill_value=0))
merge=b.join(s,how='outer')
both=merge.dropna(subset=[a.name,'公司成立日期'])
q(21,matched=len(both),left_only=len(b)-len(both),right_only=len(s)-len(both))
x=pd.concat([a,n,o],axis=1,join='inner')
q(22,common=len(x),lost=[len(v)-len(x) for v in [a,n,o]])
absent=wide.index.difference(s.index.get_level_values(0))
q(23,absent=list(absent),rows=mask.loc[absent].sum().sum())
q(24,wrong_rows=len(b.reset_index()[['Stkcd']].merge(i.reset_index()[['Stkcd']])),correct_rows=len(b.join(i,how='inner',rsuffix='_income')))
def by(v):return v.groupby(level=1)
matched=by(both).size()
q(25,matched=matched,unmatched=by(b).size()-matched)
v=(both.groupby(level=0).size()==11).sum()
q(26,firms=v,rows=11*v)
q(27,adjacent=(mask & mask.shift(axis=1,fill_value=False)).sum())
q(28,opposite=(n*o<0).sum(),zero=(n*o==0).sum())
q(29,count=a.count(),mean=a.mean(),sd=a.std(),median=a.median())
qs=[.25,.5,.75]
q(30,quartiles=n.quantile(qs),minimum=n.min(),maximum=n.max())
q(31,distribution=np.sign(o).value_counts().reindex([-1,0,1],fill_value=0),share=o.lt(0).mean())
q(32,pooled=a.mean(),firm_mean=wide.mean(axis=1).mean())
q(33,count=by(n).count(),median=by(n).median())
q(34,balanced=wide.dropna().mean(),original=wide.mean())
loss=n<0
q(35,count=[loss.sum(),(~loss).sum()],median=[o[loss].median(),o[~loss].median()])
u,y=a.sort_index().idxmax()
q(36,stock=u,year=int(y[:4]),amount=a.max())
lo,hi=n.quantile([.25,.75]);pad=1.5*(hi-lo)
q(37,below=n.lt(lo-pad).sum(),above=n.gt(hi+pad).sum())
clip=l.clip(*l.quantile([.01,.99]))
q(38,before=l.mean(),after=clip.mean(),changed=l.ne(clip).sum())
q(39,r=a.corr(l),count=len(a))
q(40,mean=(o-n).mean(),median=(o-n).median())
nw=n.unstack();ends=nw.iloc[:,[0,-1]].dropna()
q(41,count=len(ends),start=ends.iloc[:,0].median(),end=ends.iloc[:,1].median())
q(42,quartiles=wide.median(axis=1).quantile(qs),pooled=a.quantile(qs))
num=by(x).size()
q(43,count=num,peaks=[int(d[:4]) for d in num[num==num.max()].index])
q(44,rates=matched/by(b).size(),base=by(b).size())
q(45,q25=wide.quantile(.25),median=wide.median(),q75=wide.quantile(.75))
q(46,share=by(loss).mean(),count=by(n).count())
q(47,quadrants=[((n>0)&(o>0)).sum(),((n<0)&(o>0)).sum(),((n<0)&(o<0)).sum(),((n>0)&(o<0)).sum()])
lw=l.unstack()
q(48,start=lw.iloc[:,0].quantile(qs),end=lw.iloc[:,-1].quantile(qs))
q(49,present=mask.sum(),gaps=(~mask).sum().sum())
q(50,fixed=nw.loc[complete].median(),all_yearly=nw.median())
def conv(x):return x.item() if isinstance(x,np.generic) else x.tolist()
ans=json.loads(json.dumps(ans,default=conv,allow_nan=False))
import csv,statistics as st,collections
from statistics import mean,median
from decimal import Decimal
D=base/'shared'
def read(f):return json.loads(f.read_text('utf8'))
origin=read(p/'build_inputs/mapping.json')
prior=ans
ans={r['id']:prior[r['origin']] for r in origin if r['origin'] in prior}
ans['Q22']['unmatched']=len(b.index.difference(s.index))
ans['Q48']['axis']=int(((n==0)|(o==0)).sum())
q(6,margin=False,cash=True,cash_field='C001000000')
q(12,fields=['F050201B','F050202B','F050203B','F050204C'],end_field='F050201B',average_field='F050202B')
q(14,field=a.name,unit='元')
q(15,lag_years=1)
q(16,field=n.name)
q(17,numerator=n.name)
q(18)
V={(k,int(date[:4])):float(z) for (k,date),z in b.A001107000.items() if pd.notna(z)}
A={(k,int(date[:4])):z for (k,date),z in a.items()}
L={(k,int(date[:4])):z for (k,date),z in l.items()}
N={(k,int(date[:4])):z for (k,date),z in n.items()}
R={k:L[k]/z for k,z in A.items()}
H=dict(A);H.update({(k,2014):z for k,z in prev.items()})
q(21,field='A001107000',blank=len(A)-len(V),zero=sum(z==0 for z in V.values()),nonzero=sum(z!=0 for z in V.values()))
with (D/'TRD_Mnth.csv').open(encoding='utf-8-sig') as fp:rows=list(csv.DictReader(fp))
M={};months=collections.defaultdict(list);ret={};dec={}
for row in rows:
 y,mo=map(int,row['Trdmnt'].split('-'));k=row['Stkcd'];j=(k,y*12+mo-1)
 M[j]=row;months[k,y].append(mo)
 if row['Mretwd']:ret[j]=float(row['Mretwd'])
 if mo==12:dec[k,y]=row
years=range(2015,2026)
full=sum(len(set(z))==12 for z in months.values())
q(31,pairs=len(months),full=full,partial=len(months)-full)
cap={k:float(z['Msmvttl'])*1000 for k,z in dec.items() if z['Msmvttl']}
match=A.keys()&cap.keys()
q(32,matched=len(match),missing=len(A)-len(match),annual=[sum(t==y for _,t in match) for y in years])
for idx,table,field,vals in [(34,'FI_T1','F011201A',R),(35,'FI_T5','F050201B',{k:N[k]/A[k] for k in A})]:
 ref=sheet(field,keys+['Typrep','Source',field])
 diff=[abs(vals[k,int(t[:4])]-float(z)) for k,t,u,src,z in ref.values if t.endswith('12-31') and '2015'<=t<'2026' and u=='A' and float(src)==0 and z]
 q(idx,field=field,mean=mean(vals.values()),pairs=len(diff),different=sum(z>1e-6 for z in diff))
q(36,assets_mean=mean(A.values())/10000,lev_mean=mean(R.values()))
def pair(j,seq,**kw):
 x=list(seq);q(j,count=len(x),mean=mean(x),**kw)
def compound(lo,hi,anchor=lambda t:True):
 for k,t in M:
  if not anchor(t):continue
  try:yield math.prod(1+ret[k,t+delta] for delta in range(lo,hi+1))-1
  except KeyError:pass
pair(37,compound(0,11,lambda t:t%12==0))
q(51,field='DeclareDate',marked=int(b.IfCorrect.sum()),usable=False)
pairs=[(Decimal(z['Mretwd']),Decimal(z['Mretnd'])) for z in rows if z['Mretwd'] and z['Mretnd']]
q(52,events=False,pairs=len(pairs))
ids={(k,int(t[:4])):v for (k,t),v in s['上市公司ID'].items()}
counter=collections.Counter((v,y) for (_,y),v in ids.items())
q(53,id='上市公司ID',firms=len(set(ids.values())),duplicate=sum(z>1 for z in counter.values()))
q(54,rows=len(rows),lost=len(rows)-len(months),duplicates=len(rows)-len(M))
for j,cut in [(55,6),(56,4)]:
 seq=[];early=0
 for k,t in M:
  y,mo=divmod(t,12)
  if mo<cut and (k,y-1) in H:early+=1
  src=(k,y-2 if mo<cut else y-1)
  if src in H:seq.append(H[src])
 pair(j,seq,**({'early':early} if j==56 else {}))
for j,lo,hi in [(57,-1,-1),(58,-12,-2),(59,1,1),(60,1,3)]:pair(j,compound(lo,hi))
pair(61,compound(0,11,lambda t:t%12==4))
for j in [62,63]:pair(j,(H[k,y-(j-60)] for k,y in A if (k,y-(j-60)) in H))
pair(64,compound(1,1,lambda t:t%3==2))
q(65,assets=a.name,ret='Mretwd')
missing=A.keys()-V.keys()
def counts(keys):return [sum(t==y for _,t in keys) for y in years]
miss,tot=counts(missing),counts(A)
q(66,rates=[j/k for j,k in zip(miss,tot)])
q(67,before=mean(V.values()),after=math.fsum(V.values())/len(A))
def grouped(x,fn):return {y:fn([v for (_,t),v in x.items() if t==y]) for y in years}
med=grouped(V,median)
fills={j:[] for j in range(68,74)}
mu,mid=mean(V.values()),median(V.values())
for k,t in missing:
 fills[68].append(mu);fills[69].append(mid);fills[70].append(med[t])
 left=max((y for y in years if y<t and (k,y) in V),default=None)
 right=min((y for y in years if y>t and (k,y) in V),default=None)
 if left:fills[71].append(V[k,left])
 if right:fills[72].append(V[k,right])
 if left and right:fills[73].append(((right-t)*V[k,left]+(t-left)*V[k,right])/(right-left))
for j,vs in fills.items():q(j,filled=len(vs),remaining=len(missing)-len(vs),mean=mean(list(V.values())+vs))
med=grouped(A,median)
sm={k for k,z in A.items() if z<=med[k[1]]}
q(74,small=len(sm&missing)/len(sm),large=len(missing-sm)/(len(A)-len(sm)))
q(75,all_mean=mean(A.values()),complete_mean=mean(A[k] for k in V),removed=len(missing))
pair(76,compound(0,2,lambda t:t%3==0))
pair(77,(cap[k] for k in match))
pair(78,(R[k,t//12] for k,t in M if (k,t//12) in R))
fl={k:float(z['Msmvosd'])*1000 for k,z in dec.items()}
q(79,total=mean(cap.values()),floating=mean(fl.values()),above=sum(fl[k]>v for k,v in cap.items()))
assert all(z*10**9==int(z*10**9) for pair0 in pairs for z in pair0)
q(80,different=sum(abs(int(x*10**9)-int(y*10**9))>1000 for x,y in pairs),spread=float(mean(x-y for x,y in pairs)))
dated=[(r['Stkcd'],r['Capchgdt']) for r in rows if r['Capchgdt']]
q(81,dated=len(dated),distinct=len(set(dated)),identified=False)
q(82,short=sum(float(r['Ndaytrd'])<10 for r in rows if r['Ndaytrd']),zero=sum(float(r['Mnshrtrd'])==0 for r in rows if r['Mnshrtrd']))
pair(83,(1000*float(r['Msmvttl'])/float(r['Mclsprc']) for r in rows if r['Mclsprc'] and float(r['Mclsprc'])>0))
q(84,missing=len(M)-len(ret),zero=sum(v==0 for v in ret.values()),gap=math.fsum(ret.values())/len(M)-mean(ret.values()))
pair(85,(fl[k]/v for k,v in cap.items() if v>0))
E=b.A003000000
q(86,negative=int((E<0).sum()),zero=int((E==0).sum()),mean=mean(n.at[k]/z for k,z in E.items() if z>0))
pair(87,(z/A[k] for k,z in N.items() if z<0 and A[k]>0))
q(88,yuan=mean(math.log(z) for z in A.values() if z>0),wan=mean(math.log(z/10000) for z in A.values() if z>0),excluded=sum(z<=0 for z in A.values()))
def limits(x):
 qt=st.quantiles(x,n=100,method='inclusive');return qt[0],qt[-1]
def wins(x):
 lo,hi=limits(x.values());return {k:min(hi,max(lo,z)) for k,z in x.items()}
wl,wa=wins(L),wins(A)
q(89,first=mean(wl[k]/wa[k] for k in A),last=mean(wins(R).values()))
annual={}
for y in years:annual.update(wins({k:z for k,z in L.items() if k[1]==y}))
q(90,annual=mean(annual.values()),pooled=mean(wl.values()),changed=sum(annual[k]!=L[k] for k in L))
lo,hi=limits(N.values());kept=[x for x in N.values() if lo<=x<=hi]
q(91,kept=len(kept),trim=mean(kept),winsor=mean(wins(N).values()))
for j,w in [(92,cap),(93,fl)]:
 z=[k for k in R if w.get(k,0)>0]
 q(j,count=len(z),weighted=math.fsum(R[k]*w[k] for k in z)/math.fsum(w[k] for k in z),equal=mean(R[k] for k in z))
q(94,missing=miss,base=tot)
common=ids.keys()&A.keys()
q(95,hash=hashlib.sha256((D/'FS_Combas.xlsx').read_bytes()).hexdigest(),rows=len(common))
q(96,before=len(A),after=len(common),lost=counts(A.keys()-common))
q(97,all_rows=len(ids),balanced=sum(z for z in collections.Counter(ids.values()).values() if z==11))
import random
ar=list(A.values());random.Random(42).shuffle(ar)
q(98,mean=mean(ar),stable=round(mean(ar),2)==round(mean(A.values()),2))
q(99,rows=len(common),keys=len({(ids[k],k[1]) for k in common}))
panel=sorted((ids[k],k[1],k[0],A[k],L[k],N[k],R[k],N[k]/A[k]) for k in common)
q(100,rows=len(panel),firms=len({r[0] for r in panel}),lev_mean=mean(r[-2] for r in panel),roa_mean=mean(r[-1] for r in panel))
def near(x,y):return math.isclose(x,y,abs_tol=1e-9,rel_tol=1e-12)
for file,width in [('keys',2),('panel',8)]:
 with (p/(file+'.csv')).open(encoding='utf8') as fp:
  data=list(csv.reader(fp))[1:];assert len(data)==len(panel)
  for x,y in zip(data,panel):
   assert len(x)==width
   for j,u in enumerate(x):assert u==str(y[j]) if j<3 else near(float(u),y[j])
with (p/'stats.csv').open(encoding='utf8') as fp:
 data=list(csv.reader(fp))[1:];assert len(data)==5
 for j,row in enumerate(data,3):
  vals=[x[j] for x in panel]
  ref=[len(vals),mean(vals),st.stdev(vals),min(vals),*st.quantiles(vals,method='inclusive'),max(vals)]
  assert len(row)==9 and all(near(float(x),y) for x,y in zip(row[1:],ref))
ans=json.loads(json.dumps(ans,default=conv,allow_nan=False))
gold=read(p/'gold.json')
assert len(ans)==100 and ans.keys()==gold.keys()
def same(x,y):
 if isinstance(y,list):return len(x)==len(y) and all(same(i,j) for i,j in zip(x,y))
 return near(x,y) if isinstance(y,float) else x==y
fail=[]
for k in sorted(ans):
 for j in ans[k].keys()|gold[k].keys():
  if not same(ans[k].get(j),gold[k].get(j)):fail.append([k,j,ans[k].get(j),gold[k].get(j)])
report=dict(tasks=len(ans),objective_fields=sum(map(len,gold.values())),failed=fail,panel_rows=len(panel),stats_rows=len(data),manual_review='pending',gold_sha256=hashlib.sha256((p/'gold.json').read_bytes()).hexdigest())
(p/'independent.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
print(report);assert not fail
