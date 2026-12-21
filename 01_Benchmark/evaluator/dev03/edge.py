"""Build separate controlled packs. Never touch the frozen inputs or old runs."""
import json, sys, zipfile, re
from pathlib import Path
import pandas as pd
import compact, run

home=run.root/'exports'/'DEV03_edge_v1'
keyfile=run.p/'edge_v1.json'
ids=('Q22','Q26','Q27','Q34','Q35')

def hashes(d):
    return {str(f.relative_to(d)):run.digest(f) for f in [d/'TASK.md',d/'task.json',*(d/'data').iterdir()]}

def reference_case(f,field,values):
    # Blank out the 12 largest ratios and perturb one other reference only.
    keys=values.sort_values(ascending=False).index[:13]
    edits={(s,str(y)+'-12-31'):i for i,(s,y) in enumerate(keys)}
    used=set()
    with zipfile.ZipFile(f) as src, zipfile.ZipFile(f.with_suffix('.tmp'),'w',zipfile.ZIP_DEFLATED) as out:
        for name in src.namelist():
            data=src.read(name)
            if name=='xl/worksheets/sheet1.xml':
                rows=data.split(b'</row>')
                def cells(row):
                    return [re.sub(rb'<[^>]+>',b'',c).decode().strip() for c in row.split(b'</c>')[:-1]]
                col=cells(rows[0]).index(field)
                for n,row in enumerate(rows[3:-1],3):
                    if b'-12-31</t>' not in row[:360]:continue
                    v=cells(row)
                    k=v[0],v[2]
                    if k not in edits or v[3]!='A' or float(v[4])!=0:continue
                    assert k not in used and abs(float(v[col])-values.loc[k[0],int(k[1][:4])])<=1e-6
                    used.add(k)
                    parts=row.split(b'</c>')
                    prefix=parts[col].split(b'>')[0].split(b' t=')[0]
                    parts[col]=prefix+(b'><v>9.87654321</v>' if edits[k]==12 else b'>')
                    rows[n]=b'</c>'.join(parts)
                data=b'</row>'.join(rows)
            out.writestr(name,data)
    assert len(used)==13
    f.with_suffix('.tmp').replace(f)
    import source
    ref=source.target(source.table(f.stem,f))[field].replace('',float('nan')).astype(float)
    ref.index.names=values.index.names
    cmp=values.to_frame('calc').join(ref.rename('ref')).dropna()
    assert len(cmp)==len(values)-12 and abs(cmp.calc.mean()-values.mean())>0.0001
    different=int(((cmp.calc-cmp.ref).abs()>1e-6).sum())
    assert different==1
    return dict(field=field,pairs=len(cmp),different=different,mean=float(values.mean()))

def build():
    from metrics import df,lev,roa
    if keyfile.exists() or home.exists():raise FileExistsError('edge_v1 already exists')
    answers={}
    assets=set(df.index)
    for k in ids:
        d=home/k
        compact.pack_one(k,d)
        msg='本包含受控测试数据，仅用于方法检验，不作真实企业事实推断。'
        t=run.get(d/'task.json')
        t['instruction']+=msg
        (d/'task.json').write_text(json.dumps(t,ensure_ascii=False,indent=2),'utf8')
        (d/'TASK.md').write_text(compact.render(k).replace(run.tasks[k]['instruction'],t['instruction']),'utf8')
        if k in ids[:3]:
            f=d/'data/上市公司基本信息.xlsx'
            x=pd.read_excel(f,dtype=str)
            code='股票代码'
            date='统计截止日期'
            x=x[x[code]!=df.index[0][0]].copy()
            mask=x[date].str.fullmatch(r'20(1[5-9]|2[0-5])-12-31',na=False)
            valid=x.index[mask]
            x.loc[valid[:3],'公司成立日期']=None
            x.loc[valid[-1],code]='999999'
            x.to_excel(f,index=False)
            s=pd.read_excel(f,dtype=str)
            s=s[s[date].str.fullmatch(r'20(1[5-9]|2[0-5])-12-31',na=False)]
            basic=set(zip(s[code],s[date].str[:4].astype(int)))
            absent=sorted({i for i,y in assets}-{i for i,y in basic})
            assert len(basic)==len(s) and len(absent)==1 and basic-assets and len(s[s['公司成立日期'].isna()])==3
            ans={'Q22':dict(rows=len(s),blank=3,unmatched=len(assets-basic)),
                 'Q26':dict(matched=len(assets&basic),left_only=len(assets-basic),right_only=len(basic-assets)),
                 'Q27':dict(absent=absent,rows=sum(i in absent for i,y in assets))}[k]
        else:
            name,values=('FI_T1.xlsx',lev) if k=='Q34' else ('FI_T5.xlsx',roa)
            ans=reference_case(d/'data'/name,run.gold[k]['field'],values)
        assert not run.score(k,ans,ans)['wrong'] and run.score(k,run.gold[k],ans)['wrong']
        answers[k]=dict(files=hashes(d),answer=ans)
        print(k,ans,flush=True)
    keyfile.write_text(json.dumps(answers,indent=2,ensure_ascii=False),'utf8')

def grade(k):
    case=run.get(keyfile)[k]
    if hashes(home/k)!=case['files']:raise ValueError('input changed')
    return run.grade_output(k,home/k/'output',case['answer'])

if __name__=='__main__':
    if sys.argv[1:]==['build']:build()
    elif len(sys.argv)==2 and sys.argv[1] in ids:print(grade(sys.argv[1]))
    else:raise SystemExit('edge.py build | Q22 | Q26 | Q27 | Q34 | Q35')

