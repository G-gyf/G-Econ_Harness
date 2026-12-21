from pathlib import Path
import io,zipfile,re,json,collections,csv,html,concurrent.futures,shutil
p=Path(__file__).resolve().parent
root=p.parents[1];base=root/'benchmark/DEV03';d=base/'shared';d.mkdir(parents=True,exist_ok=True)
sample=set(json.loads((p/'build_inputs/stocks.json').read_text('utf8')))
# Reuse the frozen DEV03 financial tables. Refresh only basic and monthly inputs.
for name in ['FI_T1','FI_T5','FS_Combas','FS_Comins','FS_Comscfd']:
 for suffix in ('.txt','.xlsx'):
  assert (d/(name+suffix)).is_file(),name
def scan(f):
 results={}
 with zipfile.ZipFile(f) as a:
  for name in a.namelist():
   if not name.endswith('.xlsx'):continue
   n=name[:-5]
   if n=='上市公司基本信息':continue
   keep=n in ['STK_LISTEDCOINFOANL','TRD_Mnth']
   if keep:(d/(n+'.txt')).write_bytes(a.read(next(k for k in a.namelist() if k.endswith('.txt'))))
   with zipfile.ZipFile(io.BytesIO(a.read(name))) as z,z.open('xl/worksheets/sheet1.xml') as fp:
    tail=b'';years=collections.Counter();end=collections.Counter();rows=[];count=0;last=''
    col=b'B' if n.startswith('TRD_') and n!='TRD_Co' else b'C'
    rx=re.compile(rb'<c r="'+col+rb'\d+"[^>]*><is><t>(\d{4}(?:-\d\d(?:-\d\d)?)?)</t>')
    while chunk:=fp.read(2**21):
     buf=tail+chunk;ix=buf.rfind(b'</row>')+6
     if ix==5:tail=buf;continue
     tail=buf[ix:];buf=buf[:ix];count+=buf.count(b'</row>')
     for date in rx.findall(buf):
      t=date.decode();years[t[:4]]+=1;last=max(last,t)
      if t.endswith('-12-31') or len(t)==4 or len(t)==7 and t.endswith('-12'):end[t[:4]]+=1
     if keep:
      for r in buf.split(b'</row>')[:-1]:
       if len(rows)>=3 and r.split(b'<t>',1)[1][:6].decode() not in sample:continue
       v=[html.unescape(re.sub(rb'<[^>]+>',b'',c).decode().strip()) for c in r.split(b'</c>')[:-1]]
       if len(rows)<3 or ('2014' if col==b'C' else '2015')<=v[2 if col==b'C' else 1]<'2026':rows.append(v)
    if keep:
     assert all(len(r)==len(rows[0]) for r in rows[3:])
     if col==b'C':
      import xlsxwriter
      with xlsxwriter.Workbook(d/name,{'constant_memory':True,'strings_to_formulas':False,'strings_to_urls':False}) as w:
       ws=w.add_worksheet()
       for j,r in enumerate(rows):
        for k,x in enumerate(r):ws.write_string(j,k,x)
     else:
      with (d/(n+'.csv')).open('w',encoding='utf-8-sig',newline='') as out:csv.writer(out).writerows([rows[0]]+rows[3:])
    results[n]=dict(rows=count-3,dates=sum(years.values()),years=years,end=end,last=last,sampled=max(0,len(rows)-3))
    print(n,count-3,sum(years.values()),last,years['2024'],years['2025'],flush=True)
 return results
files=sorted((root/'data').glob('*.zip'),key=lambda f:(not f.name.startswith(('上市','月个股')),-f.stat().st_size))
with concurrent.futures.ThreadPoolExecutor(4) as pool:
 allrows={'上市公司基本信息':json.loads((p/'basic.json').read_text('utf8'))}
 for job in concurrent.futures.as_completed([pool.submit(scan,f) for f in files]):
  allrows.update(job.result());(p/'coverage.json').write_text(json.dumps(allrows,indent=1),'utf8')
