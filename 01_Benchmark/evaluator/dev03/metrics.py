from pathlib import Path
import json,hashlib
import pandas as pd,numpy as np
p=Path(__file__).resolve().parent;base=p.parents[1]/'benchmark/DEV03';d=base/'shared'
def read(f):return f.read_text('utf8')
def get(f):return json.loads(read(f))
def dump(f,x):f.write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False,default=lambda x:x.item()),'utf8')
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def annual(name,cols):
 import source
 return source.table('FS_Com'+name)[list(cols)].replace("",np.nan).astype(float).rename(columns=cols).rename_axis(['Stkcd','year'])
allb=annual('bas',dict(A001000000='assets',A002000000='debt',A003000000='equity',A001107000='v'))
df=allb.join(annual('ins',dict(B002000000='profit',B001101000='revenue')))
df=df[df.index.get_level_values(1)>=2015].copy()
s=pd.read_excel(d/'上市公司基本信息.xlsx',dtype=str)
s=s[s['统计截止日期'].str.match('20(1[5-9]|2[0-5])-12-31')].copy()
s=s.set_index(['股票代码',s['统计截止日期'].str[:4].astype(int)],verify_integrity=True).sort_index()
s.index.names=df.index.names
m=pd.read_csv(d/'TRD_Mnth.csv',dtype={'Stkcd':str})
m['year']=m.Trdmnt.str[:4].astype(int);m['month']=m.Trdmnt.str[-2:].astype(int)
m=m.set_index(['Stkcd','year','month'],verify_integrity=True).sort_index()
a,l,n,v=df.assets,df.debt,df.profit,df.v
lev=l/a;roa=n/a
joint=df.join(s[['上市公司ID']],how='inner')
assert joint[['assets','profit','debt','上市公司ID']].notna().all().all() and (joint.assets>0).all()
if __name__=='__main__':print(s.shape,joint.shape,s['上市公司ID'].nunique(),s['公司成立日期'].isna().sum(),m.shape,m.Markettype.unique(),m[['Mretwd','Mretnd','Msmvosd','Msmvttl']].isna().sum(),df.shape,df.isna().sum())

