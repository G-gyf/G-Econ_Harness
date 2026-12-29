"""Build an offline publication from one checked candidate, never from a trial."""
import csv
import json
import math
import re
from itertools import islice
from pathlib import Path
from project import digest

LABELS = dict(observations='观测数', valid='有效观测', missing='缺失', mean='均值', n='样本量',
              final_rows='最终观测', final_stocks='证券数', final_months='月份数', raw_rows='原始观测',
              months='月份数', sd='标准差', median='中位数', min='最小值', max='最大值', beta='系数',
              nw_t='NW t 值', nw_p='NW p 值', t='t 值', p='p 值', avg_r2='平均 R²', r2='R²',
              model='模型', term='变量', variable='变量', coefficient='系数', total='合计', rows='行数',
              primary_raw='原始值', robust_winsor='缩尾', lag_ret_beta='滞后收益率', alpha='截距',
              period_a_rows='研究期间', period_a_valid_current='当期有效', a_share_rows='A 股范围')
FLOW = ('raw_rows','a_share_rows','period_a_rows','period_a_valid_current','final_rows')

def load(path, default=None):
    return json.loads(path.read_text('utf-8-sig')) if path.is_file() else default

def scalars(value, path=()):
    if isinstance(value,dict):
        for key,item in value.items():
            yield from scalars(item,path+(key,))
    elif isinstance(value,list):
        for i,item in enumerate(value[:50]):
            yield from scalars(item,path+(str(i),))
    elif type(value) in (float,int) and math.isfinite(value):
        yield path,value

def sections(raw):
    result=[]
    for line in raw.splitlines():
        match=re.match(r'^#{1,4}\s+(.+)',line)
        if match:
            result.append(dict(title=re.sub(r'^\d+[.、]\s*','',match[1]).strip(),body=''))
        else:
            if not result:
                result.append(dict(title='研究说明',body=''))
            result[-1]['body']+=line+'\n'
    return [dict(title=x['title'],body=x['body'].strip()) for x in result if x['body'].strip()]

def read_table(path):
    # Never inline unlimited sample rows in the report.
    with path.open(encoding='utf-8-sig',newline='') as f:
        rows=list(islice(csv.reader(f),242))
    if len(rows)<2 or len(set(rows[0]))!=len(rows[0]):
        return None
    cols=rows[0]
    if any(len(row)!=len(cols) for row in rows[1:]):
        return None
    return dict(columns=cols,rows=rows[1:241],truncated=len(rows)>241)

def close(a,b):
    try:
        return math.isclose(float(a),float(b),rel_tol=1e-9,abs_tol=1e-13)
    except (ValueError,TypeError,OverflowError):
        return False

def table_view(file,table,values,conflicts):
    cols=table['columns']
    model={'model','term','mean'}<=set(cols)
    if model:
        names=[x for x in ('model','term','mean','nw_t','nw_p','t','p','months','avg_r2') if x in cols]
        if {'nw_t','nw_p'}<=set(cols):
            names=[x for x in names if x not in ('t','p')]
    else:
        names=cols[:10]
    cells=[]
    for i,row in enumerate(table['rows'][:12],2):
        fields=dict(zip(cols,row))
        line=[]
        for col in names:
            v=fields[col]
            # Only compare by explicit field identity. Equal numbers alone are not a match.
            keys=([fields['model'],fields['term'],col] if model else
                  [fields['variable'],col] if 'variable' in fields else
                  [fields['metric']] if 'metric' in fields and col=='value' else
                  [col] if len(table['rows'])==1 else [])
            if model and col=='avg_r2':
                keys=[fields['model'],col]
            matches=[(p,num) for p,num in values if keys and p[-len(keys):]==tuple(keys)]
            if len(table['rows'])==1 and not model and 'metric' not in fields and 'variable' not in fields:
                matches=[(p,num) for p,num in matches if len(p)==1]
            cell=dict(value=v,source=f'{file} · 第 {i} 条记录（含表头） · {col}')
            if len(matches)==1:
                path,number=matches[0]
                cell.update(answer='answer.json / '+'/'.join(path),agrees=close(number,v),expected=number)
                if not cell['agrees']:
                    conflicts.append(cell)
            line.append(cell)
        cells.append(line)
    return dict(file=file,columns=names,rows=cells,model=model,
                partial=table['truncated'] or len(table['rows'])>12 or len(names)<len(cols))

def build(root):
    root=Path(root)
    state=load(root/'state.json')
    cfg=load(root/'config.json')
    if state.get('status')!='checked' or cfg.get('benchmark'):
        raise ValueError('仅为已验收的非测评研究生成报告')
    candidate=state.get('candidate') or {}
    version=candidate.get('round')
    files=candidate.get('artifacts') or {}
    if not version or not {'answer.json','analysis.py','evidence.md'}<=files.keys():
        raise ValueError('缺少最终候选或产物指纹')
    out=(root/'output').resolve()
    for name,sha in files.items():
        p=(out/name).resolve()
        if not p.is_relative_to(out) or not p.is_file() or digest(p)!=sha:
            raise ValueError('最终文件与验收记录不符，请核查 '+name)
    answer=load(out/'answer.json')
    raw=(out/'evidence.md').read_text('utf-8-sig')
    parts=sections(raw)
    task=(root/'TASK.md').read_text('utf-8-sig').split('\n\n请依据 data 目录')[0].strip()
    title=next((answer[k] for k in ('title','research_question','question') if isinstance(answer.get(k),str) and answer[k]),None)
    first=raw.strip().splitlines()[0] if raw.strip() else ''
    if not title or len(title)>36:
        heading=re.sub(r'(?i)\s*(evidence|研究证据|证据记录)\s*$','',first.lstrip('# ').strip())
        title=heading if first.startswith('# ') and 4<=len(heading)<=42 else (title or task.split('\n')[0])
    title=title or '研究结果'
    if cfg.get('model')=='offline-scripted' and '｜' in first:
        title=first.split('｜',1)[1].strip()+' · 统计简报'
    def explanation(keys,pattern):
        for k in keys:
            if isinstance(answer.get(k),str) and answer[k].strip():
                return answer[k].strip()
        for section in parts:
            for line in section['body'].splitlines():
                m=re.match(r'^(?:[-*]\s*)?(?:\*\*)?(?:'+pattern+r')(?:\*\*)?[：:]\s*(.+)',line)
                if m:return m[1].strip('* ')
            if re.fullmatch(pattern,section['title']):
                return section['body']
        return ''
    conclusion=explanation(('conclusion','summary','finding','answer'),'核心结论|结论|研究结论|摘要')
    findings=explanation(('findings','interpretation','discussion'),'主要发现|经济含义|结果解读')
    if not conclusion:
        conclusion,findings=findings,''
    method=explanation(('method','methodology','design'),'研究设计|方法|研究方法|估计方法')
    if not method:
        method=next((v['method'] for v in answer.values() if isinstance(v,dict) and isinstance(v.get('method'),str)),'')
    limits=explanation(('limitations','limitation'),'研究局限|局限|限制|局限性|局限与未验证项')
    values=list(islice(scalars(answer),3000))
    sample=answer.get('sample')
    sample=sample if isinstance(sample,dict) else {}
    def point(path,v):
        return dict(label=LABELS.get(path[-1],path[-1]),value=v,source='answer.json / '+'/'.join(path))
    flow=[point(('sample',k),sample[k]) for k in FLOW if type(sample.get(k)) is int]
    metrics=[point(('sample',k),sample[k]) for k in ('final_rows','final_stocks','final_months') if type(sample.get(k)) is int]
    if not metrics:
        metrics=[point(k,v) for k,v in values if len(k)==1][:4]
    if not metrics:
        metrics=[dict(point(k,v),label=' · '.join(k[-2:])) for k,v in values[:4]]
    tables=[]
    chart=None
    conflicts=[]
    def priority(name):
        return next((i for i,x in enumerate(('summary','result','regression','descript','correlation')) if x in name.lower()),6)
    for name in sorted(files,key=priority):
        if not name.lower().endswith('.csv') or re.search(r'sample|microdata|明细|样本',name,re.I):
            continue
        try:
            table=read_table(out/name)
        except (UnicodeError,csv.Error):
            continue
        if not table:continue
        cols=table['columns']
        if {'month','beta'}<=set(cols) and not chart and not table['truncated']:
            try:
                points=[(row[cols.index('month')],float(row[cols.index('beta')])) for row in table['rows']]
                if len(points)>=3 and all(math.isfinite(v) for _,v in points):
                    chart=dict(file=name,points=points)
            except ValueError:pass
        if len(tables)<4 and (priority(name)<6 or (not table['truncated'] and len(table['rows'])<=12)):
            tables.append(table_view(name,table,values,conflicts))
    row=next((r for r in reversed(state.get('lineage',[])) if r.get('round')==version),{})
    review=state.get('independent_review') or {}
    trace=[]
    if (root/'trace.jsonl').is_file():
        with (root/'trace.jsonl').open(encoding='utf8') as f:
            for line in f:
                if line.strip():trace.append(json.loads(line))
    replay=any(x.get('event')=='validation' and x.get('replay') is True and
               x.get('round')==state.get('rounds') for x in trace)
    evidence=dict(schema=1,candidate=version,inputs=load(root/'inputs.json',{}),files=files,
        checks=row.get('automatic_checks',[]),runtime=row.get('runtime_evidence',{}),
        fields=list(state.get('field_registry',{}).values()),review=review,
        review_matches=review.get('candidate')==version,replayed=replay,
        simulated=cfg.get('model')=='offline-scripted',sections=parts,sample_flow=flow,
        conflicts=conflicts,compared=sum('agrees' in c for t in tables for r in t['rows'] for c in r),
        output_rows=row.get('output_rows',{}),decisions=row.get('final_definitions',{}),
        alerts=(row.get('decision_review') or {}).get('alerts',[]))
    kind='研究报告' if method or len(tables)>1 or len(parts)>=3 else '结果简报'
    if not conclusion and parts:
        conclusion=parts[0]['body'][:450]
    # Locate numeric claims in the narrative. Do not imply semantic verification.
    numbers={}
    for token in re.findall(r'(?<![a-zA-Z_0-9])[-+−]?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][-+]?\d+)?%?',conclusion+' '+findings):
        if token in numbers or len(numbers)>=50:
            continue
        raw_number=token.replace(',','').replace('−','-').rstrip('%')
        x=float(raw_number)
        digits=len(raw_number.partition('.')[2])
        tol=0 if 'e' in raw_number.lower() or not digits else .5*10**(-digits)
        numbers[token]=['/'.join(k) for k,v in values if abs(v-x)<=tol or
                        (token.endswith('%') and abs(v*100-x)<=tol)][:5]
    evidence['narrative_numbers']=numbers
    evidence['verification']=dict(
        source='validated_artifact_hashes',numeric_scope='数值对应不证明语义、单位或因果解释正确',
        unmatched=[k for k,v in numbers.items() if not v],
        ambiguous=[k for k,v in numbers.items() if len(v)>1],
        automatic=row.get('automatic_checks',[]),issues=row.get('issues',[]),
        runtime=row.get('runtime_evidence',{}),diagnostics=[
            state['auto_memory'][d['key']] for d in state.get('diagnostics',[])
            if d['key'] in state.get('auto_memory',{})])
    report=dict(schema=1,kind=kind,title=title,task=task,candidate=version,version=cfg.get('version',''),
                conclusion=conclusion,findings=findings,method=method,limitations=limits,metrics=metrics,tables=tables,chart=chart,
                results=[dict(point(k,v),label=' / '.join(k)) for k,v in values[:100]],
                warnings=len(conflicts))
    return report,evidence

def publish(root, destination=None):
    from report_view import page, markdown
    from tempfile import TemporaryDirectory
    from os import replace
    root=Path(root)
    report,evidence=build(root)
    target=Path(destination) if destination else root/'publication'
    target.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=target) as tmp:
        stage=Path(tmp)
        for name,obj in [('report',report),('evidence',evidence)]:
            (stage/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
            (stage/(name+'.html')).write_text(page(report,evidence,name),'utf8')
        (stage/'report.md').write_text(markdown(report,evidence),'utf8')
        (stage/'evidence.md').write_text((root/'output/evidence.md').read_text('utf-8-sig')+
            '\n\n## 程序核验记录\n\n数值对应只核对数值，语义与因果解释需另核。\n\n'
            +'~~~~json\n'+json.dumps(evidence['verification'],ensure_ascii=False,indent=2)+'\n~~~~\n','utf8')
        for p in stage.iterdir():
            replace(p,target/p.name)
    return target
