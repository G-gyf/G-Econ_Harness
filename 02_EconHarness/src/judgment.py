"""Benchmark-only governance. Use public task text and observed inputs only."""
import re
import time
from contextlib import contextmanager
from pathlib import PurePosixPath

RULES = (
    '题库自主作答。默认选一个最有依据的主方案，说明假设与局限，不按显著性选择。'
    '题目要求的比较均随主程序完成。无具体缺陷请 finish。'
    '只有必需文件确实缺失且无替代才 report_blocker，附 missing_file、alternatives_checked 和 reason，保留能交付的工作。'
    '工具适用时优先 execute_plan 和 datasets，特殊口径可编程，仍须核对字段、时点和样本。'
)
OPTION = ('可选敏感性默认不做。确有必要时 run_code 附 sensitivity 对象，alternatives 为两个合理口径的列表，'
          'impact 和 diagnostic 分别说明实质影响和廉价诊断为何不足。只 print 差异，独立执行一次，不修改主答案。')
ROUTES = (
    ('panel_change',r'滞后\s*(?:一|两|\d+)\s*年|上年|上一年|年度差分|年增长|收入同比'),
    ('winsorize',r'缩尾|winsori'),
    ('standardize',r'标准分数|z[- ]?score|标准化(?!均值差|偏差|差)'),
    ('describe_table',r'描述性?统计|缺失率|缺失比例|四分位'),
    ('rank_group',r'分位分组|五分组|十分组|分位数组'),
    ('correlation',r'相关系数|pearson|spearman'),
    ('merge_audit',r'合并(?!财务|报表|表|口径)|按.{1,12}键匹配|拼接|跨表连接'),
    ('compare_samples',r'共同样本|样本一致|相同样本'),
    ('construct_variable',r'比率|占比|比值|资产负债率|现金比|杠杆率'),
)

def subject(task):
    return re.split(r'(?m)^#+[^\n]*交付协议',task,1)[0]

def routes(task,tools):
    body=subject(task)
    return [name for name,pattern in ROUTES if name in tools and re.search(pattern,body,re.I)]

def ready(state):
    return state['valid_program'] and (state.get('completion_review') or {}).get('ready',False)

def available(state,total,left):
    if state['judgment'].get('delivery_only'):
        return 0.
    return max(0.,min(.15*total-state['judgment']['spent_s'],left()-.20*total))

def context(state,total,left):
    j=state['judgment']
    remaining=available(state,total,left)
    result=dict(extra_s=int(remaining),priority='交付' if remaining<1 else '主方案')
    if ready(state) and not j.get('sensitivity') and remaining>=1:
        result['optional']=OPTION
    return result

@contextmanager
def budget(state,total,left,kind,log):
    start=time.monotonic()
    limit=available(state,total,left)
    def remaining():
        return max(0.,min(limit-(time.monotonic()-start),left()-.20*total))
    try:
        yield remaining
    finally:
        elapsed=time.monotonic()-start
        state['judgment']['spent_s']+=elapsed
        log('extra_cost',kind=kind,duration=elapsed,limit_s=limit)

def nonempty(v):
    return isinstance(v,str) and bool(v.strip())

def redirect(action,state,task,inputs,log):
    """Refuse to convert academic doubt into a terminal missing-input status."""
    if action['action'] not in ('report_blocker','request_approval'):
        return action
    name=action.get('missing_file')
    present={PurePosixPath(p).name.casefold() for p in inputs}
    if (action['action']=='report_blocker' and nonempty(name) and
            re.fullmatch(r'[^/\\\r\n]+\.(?:csv|xlsx?|dta|parquet|json|txt)',name,re.I)
            and re.search(r'(?<![A-Za-z0-9_.-])'+re.escape(name)+r'(?![A-Za-z0-9_-])',subject(task),re.I)
            and name.casefold() not in present and nonempty(action.get('alternatives_checked'))
            and nonempty(action.get('reason'))):
        state['judgment']['missing']=dict(file=name,alternatives=action['alternatives_checked'][:400])
        log('missing_input',file=name)
        return action
    j=state['judgment']
    j['redirects']=j.get('redirects',0)+1
    log('redirect',kind=action['action'],ready=ready(state))
    if ready(state):
        return dict(action='finish',reason=action.get('reason'))
    if j['redirects']>=2:
        j['delivery_only']=True
    raise ValueError('未核实必需文件缺失。请按现有证据选定主方案并执行，注明局限，不能等待审批。')

def authorize(action,state,total,left):
    j=state['judgment']
    spec=action['sensitivity']
    if action['action']!='run_code' or not ready(state):
        raise ValueError('请先完成主方案。题目要求的比较纳入主程序。')
    if j.get('sensitivity') or available(state,total,left)<1:
        raise ValueError('可选分析次数或时间不足，请交付。')
    choices=spec.get('alternatives') if isinstance(spec,dict) else None
    if not (isinstance(choices,list) and len(choices)>=2 and all(map(nonempty,choices))
            and len({v.strip().casefold() for v in choices})>=2
            and nonempty(spec.get('impact')) and nonempty(spec.get('diagnostic'))):
        raise ValueError('额外复算依据不足，保留主方案并交付。')
    j['sensitivity']=dict(round=state['rounds'],basis=spec)
