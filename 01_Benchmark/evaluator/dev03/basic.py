import openpyxl,io,json,zipfile,collections
from pathlib import Path
p=Path(__file__).resolve().parent
root=p.parents[1];d=root/'benchmark/DEV03/shared'
sample=set(json.loads((p/'build_inputs/stocks.json').read_text('utf8')))
a=zipfile.ZipFile(root/'data/上市公司基本信息.zip')
(d/'上市公司基本信息.txt').write_bytes(a.read('数据说明.txt'))
ws=openpyxl.load_workbook(io.BytesIO(a.read('上市公司基本信息.xlsx')),read_only=True).active
ws.reset_dimensions();it=ws.values
w=openpyxl.Workbook(write_only=True);out=w.create_sheet()
out.append(next(it));years=collections.Counter();end=collections.Counter();picked=collections.Counter()
for r in it:
 t=str(r[2]);years[t[:4]]+=1
 if t.endswith('12-31'):end[t[:4]]+=1
 if r[0] in sample and '2014'<=t<'2026':out.append(r);picked[t[:4]]+=1
w.save(d/'上市公司基本信息.xlsx')
print(years,end,picked)
(p/'basic.json').write_text(json.dumps(dict(rows=sum(years.values()),dates=sum(years.values()),years=years,end=end,sampled=sum(picked.values()),last=max(end)+'-12-31')),'utf8')
