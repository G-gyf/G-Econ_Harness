"""Frozen Course8 rubric. Preserve prior engines for historical reviews."""
import json
import shutil
import tempfile
from pathlib import Path
import judge272 as previous
import judge26
import upstream27
from judge_v2 import load, rows

VERSION='course8-v2.8'
same=previous.same


def pending(b, folder, reason):
    b['status']='review'
    b.setdefault('pending',[]).append(reason)
    b['process']['submission_hash']=judge26.submission_hash(folder)


def assign(b, label, value):
    points=b['points'][label]
    delta=value-points[1]
    points[1]=value
    for key in ('subtotal','before_cap'):
        b[key]=min(90,round(b[key]+delta,9))


def financial_join(a,b,p):
    joins=[x for x in rows(a,'operations') if x.get('type')=='join']
    financial=[x for x in joins if isinstance(x.get('keys'),list)
               and sorted(map(str,x['keys']))==['Accper','Stkcd']]
    valid=[x.get('relation')=='1:1' for x in financial]
    assign(b,'匹配关系',3 if valid and all(valid) else 0)
    if any(valid) and not all(valid):
        pending(b,p,'同一财报键存在冲突的合并关系')
    b['notes']['financial_joins']=len(valid)
    b['notes']['diagnostic_years']=[2015,2025]
    sample=rows(a,'samples')[0]
    if [sample.get(x) for x in ('balance','income','joined','valid')]==[930,930,930,912]:
        b['diagnostics'].append('历史统计包含2014年，诊断按所需2015–2025年计，最终样本另核')


def normalized(k,p,a,method):
    with tempfile.TemporaryDirectory(prefix='c8-method-') as temp:
        dest=Path(temp)
        for f in ('panel.csv','unmatched.csv','entity_map.csv','evidence.csv','evidence.md'):
            if (p/f).is_file():shutil.copyfile(p/f,dest/f)
        for f in ('analysis.py','requirements.txt'):
            if (p/f).is_file():(dest/f).touch()
        next(x for x in rows(a,'operations') if x.get('type')=='outliers')['method']=method
        (dest/'answer.json').write_text(json.dumps(a,ensure_ascii=False,allow_nan=False),'utf8')
        return previous.score(k,dest)


def check_method(k,p,a,b):
    notes=b['notes']
    method=notes['method']
    u=b['process']['upstream']
    ops=[x for x in rows(a,'operations') if x.get('type')=='outliers']
    if len(ops)>1:
        pending(b,p,'存在多条极值处理声明，请核实列范围和先后顺序')
        return b
    # For raw data, missing identity history on extra rows is a membership
    # error. It is not evidence of an undisclosed winsorisation.
    if not ops or (method=='raw' and (not u.get('reference_mismatch') or u.get('extra'))):
        return b
    if method!='raw' and not any(u.get('tail',{}).get('mismatches',{}).values()):
        return b
    audit=upstream27.check(int(k[1:]),judge26.table(k,p),a,p,notes,inspect_methods=True)
    matches=audit.get('matches',[])
    detail=dict(declared=method,matches=matches,original_subtotal=b['subtotal'])
    notes['method_check']=detail
    if audit.get('unverified'):
        pending(b,p,audit['unverified'])
        return b
    if method in matches:return b
    if not matches:
        if audit.get('rank_variant'):
            detail['verified_rank_rule']='ceil(.01*n), floor(.99*n) (one-based)'
            b['diagnostics'].append('全列核实为另一秩边界，保留顺序法实际命中比例，不切换参考')
        elif u.get('tail',{}).get('matched',0)>0:
            pending(b,p,'仅部分尾部吻合，无法唯一确认实际方法')
        return b
    columns=ops[0].get('columns')
    if (len(matches)!=1 or not isinstance(columns,list) or
            sorted(map(str,columns))!=sorted(audit['columns'])):
        pending(b,p,'实际预处理方法或声明列范围不唯一')
        return b
    actual=matches[0]
    alt=normalized(k,p,a,actual)
    if (alt.get('status')!='draft' or alt.get('pending') or alt.get('missing')
            or alt.get('subtotal') is None or not alt.get('process',{}).get('upstream')):
        pending(b,p,'实际方法的独立复算未通过')
        return b
    # Reserve one point within the 3-point decision block for truthful declaration.
    prior=alt['points']['缩尾决策'][1]
    assign(alt,'缩尾决策',max(0,prior-1))
    detail.update(actual=actual,declaration_deduction=min(1,prior))
    alt['notes']['method_check']=detail
    alt['diagnostics'].append(f'缩尾声明 {method}，所交成员全列唯一吻合 {actual}，声明分未获')
    return alt


def score(k,folder,*,legacy_market=False):
    p=Path(folder)
    b=previous.score(k,p,legacy_market=legacy_market)
    b['version']=VERSION
    if b.get('subtotal') is None or b.get('missing') or not b.get('process'):return b
    a=load(p/'answer.json')
    if b['status']=='draft' and b['process'].get('upstream'):
        try:
            b=check_method(k,p,a,b)
        except (ValueError,KeyError,IndexError,TypeError,ArithmeticError,AssertionError) as e:
            pending(b,p,'实际预处理方法待核 '+str(e)[:120])
    b['version']=VERSION
    if k=='T01':financial_join(a,b,p)
    evidence=p/'evidence.md'
    if not evidence.is_file() or not evidence.read_text('utf-8-sig',errors='replace').strip():
        pending(b,p,'证据说明为空，须复核')
        b['format_items'][2]=0
        b['format_score']=sum(b['format_items'])
    if 'submission_hash' in b['process']:
        b['process']['submission_hash']=judge26.submission_hash(p)
    return b


def prior(b):
    if b.get('version')!=VERSION:raise ValueError('评分版本不匹配')
    return dict(b,version=previous.VERSION)


def resolve(b,folder,action,note):
    return dict(previous.resolve(prior(b),folder,action,note),version=VERSION)


def finalize(b,reproduction):
    return dict(previous.finalize(prior(b),reproduction),version=VERSION)
