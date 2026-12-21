from pathlib import Path
import pandas as pd
import re,zipfile
def src(n):return Path(__file__).resolve().parents[2]/'benchmark/DEV03/shared'/n
B,I,C,S,T,R='FS_Combas FS_Comins FS_Comscfd STK_LISTEDCOINFOANL FI_T1 FI_T5'.split()
def table(n,path=None):
 with zipfile.ZipFile(path or src(n+'.xlsx')) as z:
  rows=z.read('xl/worksheets/sheet1.xml').split(b'</row>')[:-1]
 def vals(row):
  return [re.sub(rb'<[^>]+>',b'',cell).decode().strip() for cell in row.split(b'</c>')[:-1]]
 cols=vals(rows[0])
 data=[vals(r) for r in rows[3:] if b'-12-31</t>' in r[:360] and (n==S or b'<t>A</t>' in r[:360])]
 assert all(len(r)==len(cols) for r in data)
 t=pd.DataFrame(data,columns=cols)
 if n in [T,R]:t=t[t.Source.astype(float)==0]
 t=t[t.iloc[:,2].str.endswith('12-31')]
 if n!=S:t=t[t.Typrep=='A']
 return t.set_index([t.iloc[:,0].rename('id'),t.iloc[:,2].str[:4].astype(int).rename('year')],verify_integrity=True).sort_index()
def target(t):return t[t.index.get_level_values(1)>=2015]

