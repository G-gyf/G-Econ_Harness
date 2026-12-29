"""Activate only relevant child probes. Treat inferred evidence as advisory."""
import json
import re
import math
from project import save
import judgment

PATTERNS={
    'sample':r'\.(?:mean|count|sum|median|std|fit)\s*\(',
    'prediction':r'\.(?:sum|mean|count|std|median|min|max)\s*\(',
    'time':r'\.(?:shift|diff|pct_change)\s*\(',
    'tails':r'\.clip\s*\(',
    'identity':r'\.groupby\s*\(',
}
FIELDS={
    'sample':{'compared_line','previous_n'},
    'prediction':{'future','equal','unknown','strict'},
    'time':{'errors','gaps'},
    'tails':{'changed','missing_delta'},
    'identity':{'by_security','reused'},
}
TEXT={
    'sample':'实际运算的有效索引集合不同，请核实是否要求相同成员。',
    'prediction':'实际运算中存在超过可用时间边界的行，核实是否参与预测。',
    'time':'位置运算的结果与同实体自然年配对不符，核对截止范围和断档。',
    'identity':'按证券分组时同一代码对应多个企业，核对是否需要按实体分组。',
}
def plan(trial,task,questions,code,seconds):
    body=judgment.subject(task)
    allowed=set(questions)
    if not re.search('证券|股票|代码复用|身份|ticker|stock_code',body,re.I):
        allowed.discard('identity')
    if not re.search('共同样本|同一样本|同一批观测|样本一致',body):
        allowed.discard('sample')
    topics=[k for k,p in PATTERNS.items() if k in allowed and re.search(p,code)]
    status='planned' if topics else 'not_applicable'
    if topics and (seconds<5 or len(code)>512000):
        status='budget'
    settings={}
    if 'prediction' in topics:
        days=re.findall(r'第\s*([1-9]\d{0,4})\s*(?:日|天)\s*(?:开盘前|开始前)',body)
        if len(set(days))==1:
            settings['before_day']=int(days[0])
    if status=='planned':
        (trial/'tmp').mkdir(exist_ok=True)
        save(trial/'tmp/observe.json',dict(topics=topics,settings=settings))
    return dict(topics=topics,status=status,settings=settings)

def read(trial,plan):
    if plan['status']!='planned':
        return plan
    path=trial/'tmp/observed.json'
    if not path.exists():
        return dict(plan,status='unavailable')
    try:
        if path.is_symlink() or path.resolve()!=trial.resolve()/'tmp'/'observed.json' or path.stat().st_size>8192:
            raise ValueError()
        data=json.loads(path.read_text('utf8'))
        events=data['events']
        if not isinstance(events,list) or len(events)>12:
            raise ValueError()
        for event in events:
            kind=event['kind']
            if kind not in plan['topics'] or type(event['flag'])!=bool:
                raise ValueError()
            if set(event)!=FIELDS[kind]|{'kind','line','n','flag'}:
                raise ValueError()
            if any(type(event[k])!=int or abs(event[k])>1000000 for k in set(event)-{'kind','flag'}):
                raise ValueError()
        if (any(type(data[k])!=int or not 0<=data[k]<=200000 for k in ('rows','visits','skipped'))
                or type(data['limited'])!=bool or type(data['ms']) not in (float,int)
                or not math.isfinite(data['ms']) or not 0<=data['ms']<1e8):
            raise ValueError()
        return dict(plan,status='observed' if events else 'no_evidence',
                    **{k:data[k] for k in ('events','rows','visits','skipped','ms','limited')})
    except (ValueError,TypeError,KeyError,OSError,OverflowError,RecursionError):
        return dict(plan,status='invalid')

def messages(record):
    """Only short findings enter context, never table contents or row identifiers."""
    alerts=[]
    for e in record.get('events',[]):
        if not e['flag'] or e['kind'] not in TEXT:
            continue
        msg=TEXT[e['kind']]
        if e['kind']=='sample':
            msg+=f" 两次有效数 {e['previous_n']}、{e['n']}。"
        elif e['kind']=='prediction':
            msg+=f" 涉及 {e['future']+e['strict']*e['equal']}/{e['n']} 行。"
        elif e['kind']=='time':
            msg+=f" 差异 {e['errors']}/{e['n']} 行。"
        if msg not in alerts:
            alerts.append(msg)
    return alerts[:2]
