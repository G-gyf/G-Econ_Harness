"""Course8 v2: pure offline scoring. No submitted code is executed here."""
import market27
from gold_v2 import inputs,history,values,tasks
from judge8 import KEYS,clean,close,band
from ols_v2 import ols
import pandas as pd,numpy as np,json,math,re,sys
from pathlib import Path
def load(p):return json.loads(p.read_text('utf-8-sig'),object_pairs_hook=clean)
def rows(a,k):return [r for r in a.get(k,[]) if isinstance(r,dict)] if isinstance(a.get(k),list) else []
def first(a,k):return next(iter(rows(a,k)),{})
def keymap(t,k,a,p,notes):
    h=history().dropna(subset=['firm_id'])
    bycode={(r.Stkcd,r.year):r.firm_id for r in h.itertuples()}
    byid={(r.firm_id,r.year):r.firm_id for r in h.itertuples()}
    mode=a.get('entity_key',{}).get('type','auto')
    custom={}
    if mode=='custom_id':
        cm=pd.read_csv(p/'entity_map.csv',dtype=str)
        for r in cm.itertuples():
            key=(r.custom_id,int(r.year))
            if key in custom or (r.company_id,key[1]) not in byid:raise ValueError('自建映射冲突')
            custom[key]=r.company_id
    maps={'company_id':byid,'stock_code':bycode,'custom_id':custom}
    years=t.year if 'year' in t else [2023]*len(t)
    keys=list(zip(t.firm_id,years))
    if mode=='auto':
        hits=[m for m in ['company_id','stock_code'] if any(z in maps[m] for z in keys)]
        if len(hits)>1:raise ValueError('标识歧义，需声明类型')
        mode=hits[0] if hits else 'company_id'
    mapping=maps[mode]
    ids=[mapping.get(z,'?'+z[0]) for z in keys]
    t['firm_id']=ids
    if k in ('T05','T13'):t['match_id']=[mapping.get((v,2023),'?'+v) if v else '' for v in t.match_id]
    depth=7 if k=='T12' else 2 if k in ('T03','T04','T05','T11','T13') else 1
    def valid(i,z):
        c,y=z
        if k=='T04':y=2020
        if k=='T12':y=2025
        return all((i,j) in byid and (mode=='company_id' or mapping.get((c,j))==i)
                   for j in range(y-depth,y+1))
    rates=[np.mean([not i.startswith('?') for i in ids]),
           np.mean([(i,z[1]) in byid for i,z in zip(ids,keys)]),
           np.mean([valid(i,z) for i,z in zip(ids,keys)])]
    notes.update(mode=mode,identity=list(map(float,rates)))
    return rates
def score(k,p,scheme=True):
    if k in {f'T{i}' if i>=10 else 'T09' for i in range(9,17)}:
        from judge16 import evaluate
        return evaluate(k,Path(p))
    p=Path(p);notes={};issues=[];pending=[]
    required=['analysis.py','answer.json','evidence.md','requirements.txt']+(['panel.csv','unmatched.csv'] if k=='T01' else ['evidence.csv'])
    missing=[f for f in required if not (p/f).is_file()]
    try:a=load(p/'answer.json')
    except (OSError,ValueError):a={}
    if not isinstance(a,dict):a={}
    for x in KEYS[3:]:
        if not isinstance(a.get(x),list):
            issues.append('结构 '+x)
            a[x]=[a[x]] if isinstance(a.get(x),dict) else []
    if not isinstance(a.get('entity_key',{}),dict):a.pop('entity_key');issues.append('标识类型')
    if a.get('task_id',k)!=k:return dict(status='wrong_task',total=None)
    if not all(isinstance(a.get(x),list) for x in KEYS[3:]) or a.get('schema_version')!='0.1' or a.get('status')!='completed' or 'task_id' not in a:issues.append('结构')
    _,_,keys,cols,fields,model=tasks[k]
    if k=='T01':keys=['firm_id','year'];cols=['roa','lev','size','before_roa','before_lev','before_size']
    r=first(a,'results')
    if k=='T01' and not r:issues.append('缺少回归结果')
    if not r and fields and isinstance(a.get('results'),list) and len(a['results'])==len(fields) and all(type(z) in (float,int,bool) for z in a['results']):
        r=dict(zip(fields,a['results']));issues.append('按题面顺序恢复数组')
    if any(f not in r for f in fields):issues.append('结果缺项')
    for f in fields:
        if isinstance(r.get(f),str):
            try:r[f]=json.loads(r[f]);issues.append('结果类型')
            except ValueError:pass
    financial=k<'T07'
    src={s.get('file'):set(str(v) for v in s['fields']) if isinstance(s.get('fields'),list) else set() for s in rows(a,'sources')}
    def has(f,c):return c in src.get(f+'.xlsx',set())
    v={z.get('name'):z for z in rows(a,'variables')}
    d=v.get('roa',{}).get('definition','') if k<'T06' else 'na'
    if d not in ('end','average','na'):
        hits=re.findall(r'\b(end|average)\b',str(d)+' '+str(v.get('roa',{}).get('detail','')))
        description=str(d)+' '+str(v.get('roa',{}).get('detail',''))
        if re.search(r'平均|期初|上年|average',description):
            if 'average' not in hits: hits.extend(['ambiguous','average'])
        elif ('净利润' in description and ('总资产' in description or '资产总计' in description)
              and re.search(r'期末|年末',description) and re.search(r'[/／]|除以',description)
              and not re.search(r'或|不是|不采用|非期末|不使用',description)):
            hits.append('end')
        if len(set(hits))==1:
            d=hits[0];v['roa']['definition']=d;issues.append('ROA枚举恢复')
        else:pending.append('ROA定义待核')
    op=next((z for z in rows(a,'operations') if z.get('type')=='outliers'),{})
    m=op.get('method','raw') if financial else 'raw'
    fi=k<'T06' and has('FI_T5','F050201B' if d=='end' else 'F050203B')
    lf=financial and has('FI_T1','F011201A')
    # Only a source explicitly identified as verification-only can be ignored.
    if fi or lf:
        evidence=p/'evidence.md'
        lines=evidence.read_text(encoding='utf-8-sig',errors='replace').splitlines() if evidence.is_file() else []
        def check_only(name):
            return any(name in line and '仅用于复核' in line for line in lines)
        if fi and check_only('FI_T5.xlsx') and has('FS_Comins','B002000000'):
            fi=False;notes['roa_crosscheck']=True
        if lf and check_only('FI_T1.xlsx') and has('FS_Combas','A002000000'):
            lf=False;notes['lev_crosscheck']=True
    opts=(scheme,fi,lf)
    notes.update(source=[fi,lf],definition=d,method=m)
    if financial:
        source=[has('FS_Combas','A001000000'),lf or has('FS_Combas','A002000000'),fi or has('FS_Comins','B002000000')]
        if not all(source):pending.append('未验证财务来源')
    else:
        needed={'Stkcd','Trdmnt','Mretwd'}
        if market27.active(int(k[1:])):needed.update(market27.FIELDS[int(k[1:])])
        source=[needed<=src.get('TRD_Mnth.csv',set())]
    csvok=True;rates=[0]*3
    try:
        t=pd.read_csv(p/('panel.csv' if k=='T01' else 'evidence.csv'),dtype=str,keep_default_na=False)
        if set(t)!=set(keys+cols) or t.empty:csvok=False
        if t.empty:raise ValueError('空明细')
        if 'year' in keys:t.year=t.year.astype(int)
        if financial and len(t):rates=keymap(t,k,a,p,notes)
        if t.duplicated(keys).any() or t[keys].eq('').any().any():raise ValueError('重复或空键')
        for c in cols:
            if c not in t:t[c]=np.nan
            elif c!='match_id':t[c]=pd.to_numeric(t[c],errors='coerce')
    except (OSError,ValueError,KeyError,AttributeError) as exc:
        csvok=False;pending.append(str(exc));t=pd.DataFrame(columns=keys+cols)
    artifacts=a.get('artifacts',[])
    if k=='T01' and isinstance(next((x.get('by') for x in rows(a,'operations') if x.get('type')=='lag'),None),list):issues.append('滞后分组列数组')
    fmt=[int(not issues),int(csvok),int(not missing and isinstance(artifacts,list) and ('panel.csv' if k=='T01' else 'evidence.csv') in artifacts)]
    pts={}
    def add(name,w,ratio):pts[name]=[w,round(w*float(ratio),8)]
    try:
        if k=='T01':
            add('来源',3,np.mean(source))
            add('模型',4,first(a,'models').get('estimator')=='pooled_ols')
            notes.update(n=len(t),target=len(inputs(k,d,*opts)))
            pts=ols(p,a,t,opts)['points']
        else:
            add('来源',5,np.mean(source))
            add('模型',5,first(a,'models').get('estimator')==model)
            if financial:add('身份',3,sum(rates)/3)
            if k<'T06':add('ROA方法',2,1 if d=='end' else .5 if d=='average' else 0)
            else:add('证据登记',2,'evidence.csv' in artifacts)
            if d not in ('end','average','na') or m not in ['linear01','year_linear01','order005','order01','raw'] or (k=='T05' and m=='year_linear01'):raise ValueError('参考分支待核')
            task_num=int(k[1:])
            y,res=market27.reference(task_num) if market27.active(task_num) else values(k,d,m,*opts)
            y=y.set_index(keys)
            t=t.set_index(keys);z=t.reindex(y.index)
            common=len(t.index.intersection(y.index))
            notes.update(n=len(t),target=len(y),common=common,extra=len(t)-common,omitted=len(y)-common)
            add('样本键',8 if financial else 10,2*common/(len(t)+len(y)))
            n=first(a,'samples').get('n')
            if financial:
                add('声明行数',1,type(n)==int and n==len(t) and len(t)>0)
                add('实际行数',1,len(t)==len(y))
            else:add('行数',3,type(n)==int and n==len(t)==len(y))
            def agree(c):
                if c=='match_id':return z[c].eq(y[c]).to_numpy()
                if c in ('treated','loss','post','n','train_n'):return z[c].eq(y[c]).to_numpy()
                rounded=(fi and c in ('roa','pre_roa')) or (lf and c in ('lev','instrument'))
                return np.isclose(z[c].astype(float),y[c],rtol=0 if rounded else 1e-6,atol=5.00001e-7 if rounded else 1e-9)
            if financial:
                raw=values(k,d,'raw',*opts)[0].set_index(keys)
                continuous=[c for c in cols if c in ('roa','lev','size','instrument','pre_roa')]
                mask=np.column_stack([~np.isclose(y[c],raw[c],atol=1e-9,rtol=1e-6) for c in continuous])
                ok=np.column_stack([agree(c) for c in continuous])
                # When rounding removes no rows, demand numeric order-statistic evidence.
                proof=op.get('bounds',{})
                limits=all(len(proof.get(c,[]))==2 and close(proof[c][0],y[c].min()) and close(proof[c][1],y[c].max()) for c in continuous)
                evidence=m!='raw' and (bool((mask & ok).any()) if mask.any() else limits and ok.all())
                from tail_evidence import record
                record(mask,ok,evidence)
                add('缩尾决策',5,evidence)
                add('缩尾方法',2,(.5 if m in ('order005','year_linear01') else 1) if evidence and set(op.get('columns',[]))==set(continuous) else 0)
                add('缩尾执行',3,(ok[mask].mean() if mask.any() else ok.mean()) if evidence else 0)
            for c in cols:
                add('明细.'+c,(25 if financial else 35)/len(cols),agree(c).mean())
            for field,target in res.items():
                v=r.get(field)
                if type(target)==float:
                    ratio=band(v,target,field=='r2') if type(v) in (int,float) and math.isfinite(v) else 0
                else:ratio=type(v)==type(target) and v==target
                add('结果.'+field,30/len(fields),ratio)
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,ArithmeticError,AssertionError,OSError) as exc:
        pending.append(str(exc))
    maximum=sum(w for w,z in pts.values())
    if abs(maximum-90)>1e-6:pending.append('未全部判定')
    return dict(status='review' if pending else 'draft',version='course8-v2',points=pts,subtotal=round(sum(z for w,z in pts.values()),6),maximum=90,
        format_items=fmt,format_score=sum(fmt),issues=issues,missing=missing,pending=pending,notes=notes,reproduction='not_run',total=None)
if __name__=='__main__':print(json.dumps(score(sys.argv[1],sys.argv[2]),ensure_ascii=False,indent=2))
