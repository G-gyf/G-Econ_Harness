"""Read back submitted tables only. No reference answers or file rewrites."""
import csv
from itertools import islice
import math
import statistics
import re


def check(out,task,code):
    files=[p for p in out.glob('*.csv') if p.is_file() and not p.is_symlink()]
    if not files:
        return {}
    result={}
    if re.search(r"""float_format\s*=\s*['"]%\.\d+[gG]""",code):
        result['format']='有效数字可能截掉大金额的小数。CSV 保留原始精度，展示时再舍入。'
    if not re.search(r'n\s*[-−–]\s*1|样本标准差',task,re.I):
        return result
    try:
        tables={}
        for file in files:
            if file.stat().st_size>16_000_000:
                continue
            with file.open(encoding='utf-8-sig',newline='') as f:
                header=next(csv.reader(f),[])
                if len(header)==len(set(header)):
                    tables[file]=set(header)
        for report,fields in tables.items():
            if not {'variable','count','mean','sd'}<=fields:
                continue
            with report.open(encoding='utf-8-sig',newline='') as f:
                records=list(islice(csv.DictReader(f),101))
            names=[r['variable'] for r in records]
            if not names or not all(names) or len(names)>100 or len(names)!=len(set(names)):
                continue
            inputs=[p for p,h in tables.items() if p!=report and set(names)<=h]
            if len(inputs)!=1:
                continue
            data={n:[] for n in names}
            with inputs[0].open(encoding='utf-8-sig',newline='') as f:
                for i,row in enumerate(csv.DictReader(f)):
                    if (i+1)*len(names)>500000:
                        return result
                    for name in names:
                        value=row[name]
                        if value and value.strip().lower() not in ('','na','nan','null'):
                            x=float(value)
                            if not math.isfinite(x):
                                return result
                            data[name].append(x)
            errors=[]
            for r in records:
                values=data[r['variable']]
                expect={'count':len(values)}
                if values:
                    expect.update(mean=statistics.mean(values),min=min(values),max=max(values))
                if len(values)>1:
                    expect['sd']=statistics.stdev(values)
                    if '线性插值' in task:
                        expect.update(zip(('p25','median','p75'),statistics.quantiles(values,n=4,method='inclusive')))
                for col,ref in expect.items():
                    if col not in fields:
                        continue
                    value=float(r[col])
                    tol=0 if col=='count' else .005+2*math.ulp(ref)
                    if not math.isfinite(value) or abs(value-ref)>tol:
                        errors.append([r['variable'],col,r[col][:48],ref])
            if errors:
                result[report.name]=dict(source=inputs[0].name,differences=len(errors),
                    examples=errors[:4],instruction='回读明细按等权样本复算与导出统计值不同。核对口径及导出精度，若明细已舍入以原始计算为准。')
    except (OSError,ValueError,TypeError,KeyError,OverflowError,csv.Error):
        result['review']='部分统计列无法按数值回读，请核对空值、列名和格式。'
    return result
