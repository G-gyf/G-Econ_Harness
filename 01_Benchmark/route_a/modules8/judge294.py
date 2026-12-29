"""Course8 2.9.4. Recover explicit representations only, with independent evidence."""
from pathlib import Path
import csv, json, math, re, shutil, tempfile
import numpy as np
import judge293, judge26, judge29, upstream27 as up
from judge_v2 import load, rows
from tasks30 import tasks

VERSION='course8-v2.9.4'


def unique_contract(k,p,a):
    """A wrong label cannot redirect scoring to a different question."""
    results=rows(a,'results')
    models=rows(a,'models')
    if len(results)!=1 or len(models)!=1 or not re.fullmatch(r'T\d{2}',str(a.get('task_id',''))):
        return False
    with (p/'evidence.csv').open(encoding='utf-8-sig',newline='') as f:
        header=next(csv.reader(f),[])
    return [q for q,(_,_,keys,cols,fields,model) in tasks.items()
            if sorted(header)==sorted(keys+cols) and set(results[0])==set(fields)
            and models[0].get('estimator')==model]==[k]


def end_formula(item):
    text=' '.join(str(item.get(f,'')) for f in ('definition','detail','formula','note'))
    if re.search(r'平均|平均值|average|或|备选|替代|不采用|非期末|并非|上年|上期|期初|\bnot\b',text,re.I):
        return False
    return bool(re.search(r'(净利润|B002000000).{0,40}(除以|÷|/|／).{0,48}(资产总计|总资产|A001000000)',text,re.I)
                and re.search(r'年末|期末',text) and item.get('lag',0)==0)


def recover(k,p,a):
    """One deterministic proposal. Never rank alternative branches by score."""
    reasons=[]
    fields=tasks[k][4]
    if a.get('task_id')!=k:
        if not unique_contract(k,p,a):return []
        reasons.append(['task_id',a['task_id'],k])
        a['task_id']=k
    if k in ('T02','T03'):
        vs=[v for v in rows(a,'variables') if v.get('name')=='roa']
        if len(vs)==1 and end_formula(vs[0]):
            reasons.append(['roa',vs[0].get('definition'),'end'])
            vs[0]['definition']='end'
    ops=[r for r in rows(a,'operations') if r.get('type')=='outliers']
    if len(ops)==1 and ops[0].get('method')=='none':
        op=ops[0]
        desc=' '.join(str(op.get(f,'')) for f in ('description','detail','reason'))
        if (re.search(r'原始|原值|未做缩尾|未对.*缩尾|未缩尾',desc)
                and not any(key in op for key in ('bounds','lower','upper'))
                and not re.search(r'随后|再缩尾|后缩尾|后截尾|改用|实际缩尾',desc)):
            reasons.append(['outliers','none','raw'])
            op['method']='raw'
    result=a.get('results')
    if (isinstance(result,list) and len(result)==1 and isinstance(result[0],list)
            and len(result[0])==len(fields) and all(type(x) in (int,float,bool)
            and math.isfinite(x) for x in result[0])):
        reasons.append(['results','single_nested_row',fields])
        a['results']=[dict(zip(fields,result[0]))]
    return reasons


def normalized(k,p,a,changes,legacy_market):
    fingerprint=judge26.submission_hash(p)
    with tempfile.TemporaryDirectory(prefix='course8-294-') as tmp:
        dst=Path(tmp)
        for name in ('panel.csv','unmatched.csv','evidence.csv','entity_map.csv','evidence.md','analysis.py','requirements.txt'):
            if (p/name).is_file():shutil.copyfile(p/name,dst/name)
        (dst/'answer.json').write_text(json.dumps(a,allow_nan=False,ensure_ascii=False),'utf8')
        result=judge293.score(k,dst,legacy_market=legacy_market)
    if result.get('status')!='draft' or result.get('pending') or result.get('missing') or result.get('maximum')!=90:
        return
    info=result.get('process',{})
    u=info.get('upstream',{})
    for kind,old,new in changes:
        if kind in ('roa','outliers','task_id'):
            if not u or u.get('unverified') or u.get('reference_mismatch') or not u.get('identity_rate'):
                return
            if kind=='roa' and result['notes'].get('definition')!='end':return
            if kind=='outliers' and result['notes'].get('method')!='raw':return
            if kind=='task_id' and (u['extra'] or u['omitted'] or u['identity_rate']!=1):return
        if kind=='results' and (not info.get('results') or info['disagree'] or info['judgments']
                                or set(info['results'])!=set(new)):return
    if fingerprint!=judge26.submission_hash(p):raise ValueError('复评期间原卷变化')
    if 'submission_hash' in info:info['submission_hash']=fingerprint
    info['recovery294']=dict(changes=changes,original_sha256=fingerprint)
    result['format_items'][0]=0
    result['format_score']=sum(result['format_items'])
    return dict(result,version=VERSION)


def scope(k,p,a,b):
    """Reconstruct raw columns for the delivered rows, including surplus members."""
    n=int(k[1:])
    if n<17 or n in judge26.MARKET or b.get('pending')!=[judge29.PARTIAL]:return
    ops=[r for r in rows(a,'operations') if r.get('type')=='outliers']
    if len(ops)!=1 or ops[0].get('method')!='year_linear01':return
    op=ops[0]
    selected=op.get('columns')
    if op.get('by','year')!='year' or op.get('lower',.01)!=.01 or op.get('upper',.99)!=.99:return
    ref,cols=up.base(n,b['notes'])
    if not isinstance(selected,list) or not selected or len(set(selected))!=len(selected) or not set(selected)<set(cols):return
    info=b['process']
    gate=info.get('gate292',{})
    if gate.get('limits') or set(gate.get('alerts',[]))-set(cols):return
    mode=a.get('entity_key',{}).get('type')
    if mode not in ('stock_code','company_id'):return
    frame=judge26.table(k,p)
    z=frame.copy()
    up.identity(z,n,a,p)
    sub=z.set_index(ref.index.names,verify_integrity=True)
    raw=ref[cols].reindex(sub.index)
    extra=np.flatnonzero(~sub.index.isin(ref.index))
    if len(extra):up.extra_values(n,b['notes'],raw,extra,frame.firm_id if mode=='stock_code' else None)
    if not np.isfinite(raw).all().all():return
    expected=raw.copy()
    changed={}
    for c in cols:
        if c in selected:
            g=raw[c].groupby(level='year')
            expected[c]=raw[c].clip(g.transform('quantile',q=.01),g.transform('quantile',q=.99))
        if not up.close(expected[c],sub[c]).all():return
        changed[c]=int((~up.close(raw[c],sub[c])).sum())
        if c in selected and not changed[c]:return
    mx,old=b['points']['缩尾决策']
    given=mx*len(selected)/len(cols)
    info['scope294']=dict(changed=changed,columns=selected,verified_rows=len(sub),prior_gate=gate.copy())
    b['points']['缩尾决策'][1]=given
    for label in ('subtotal','before_cap'):
        b[label]=round(b[label]+given-old,9)
    gate.update(needs_review=False,alerts=[],level='normal',
                columns={c:dict(level='normal',reason='verified_column_scope') for c in cols})
    b.update(status='draft',pending=[],diagnostics=[v for v in b['diagnostics'] if v!='按所交成员核验，缩尾声明与明细未完全吻合'])
    return b


def score(k,folder,*,legacy_market=False):
    p=Path(folder)
    prior=judge293.score(k,p,legacy_market=legacy_market)
    if prior.get('version')!=judge293.VERSION or prior.get('task_id')!=k:
        raise ValueError('评分来源版本或题号不符')
    b=dict(prior,version=VERSION)
    if b.get('status') not in ('review','wrong_task'):return b
    try:
        a=load(p/'answer.json')
        if a.get('task_id')==k and b.get('pending')==[judge29.PARTIAL]:
            return scope(k,p,a,b) or b
        changes=recover(k,p,a)
        if changes:
            return normalized(k,p,a,changes,legacy_market) or b
    except (ValueError,KeyError,TypeError,IndexError,ArithmeticError,AttributeError,FileNotFoundError) as error:
        b['recovery_error']=str(error)[:180]
    return b
