"""Small, advisory scientific review. No evaluator, model or extra execution."""
import ast
import re
import judgment
import evidence_policy

QUESTIONS={
    'time':'历史期与当前期怎样配对，断档和筛选顺序如何处理？',
    'identity':'跨期实体键是否稳定，身份变化如何核对？',
    'tails':'保留原值或处理极值的依据、参考样本与影响？',
    'prediction':'估计和预处理时能看到哪些信息？',
    'sample':'不同结果使用哪些观测，样本差异会如何影响比较？',
}
_DECISION_FIELDS=('重要选择随 update_plan 或 run_code 的 research 登记 kind=decision，name 用问题键或自定，'
       'definition 写主方案，reason 写选择依据，impact 写影响。有合理备选再填 alternative 和 tradeoff，'
       '无需另跑。')
RESEARCH_GUIDE=(_DECISION_FIELDS+
       'quote 可摘研究要求，fact 和 fact_revision 引用 recorded_facts 的键与版本。'
       '仅处理适用问题，明确指定的方法照办，不为补说明单独重算。')
GUIDE=(_DECISION_FIELDS+
       'quote 可摘题面原文，fact 和 fact_revision 引用 recorded_facts 的键与版本。'
       '若绑定交卷字段，target 如 operations.0.method，selected 填该字段的实际代码。'
       '仅处理适用问题，明确指定的方法照办，不为补说明单独重算。')
FIELDS=('quote','fact','fact_revision','alternative','tradeoff','impact','target','selected')

def questions(task,policies,state):
    body=judgment.subject(task)
    keys=set(policies)
    if re.search(r'上年|上一年|上期|同比|差分|增长率|滞后.{0,4}年|yearly lag|annual lag',body,re.I):
        keys.add('time')
    else:
        keys.discard('time')
    if re.search(r'共同样本|同一批观测|同一样本|样本一致|样本差异',body):
        keys.add('sample')
    if re.search(r'决策时点|发布日期|公告日|可得时间|信息泄露|未来信息|预测时',body):
        keys.add('prediction')
    for item in state.get('automatic_checks',[])[-12:]:
        key={'time_keys':'time','summary':'sample'}.get(item['check'],item['check'])
        if key in QUESTIONS and item['result'].get('level') in ('WARN','FAIL'):
            keys.add(key)
    return {k:v for k,v in QUESTIONS.items() if k in keys}

def metadata(item):
    return {k:item[k] for k in FIELDS if k in item}

def field(answer,path):
    value=answer
    if not isinstance(path,str) or len(path)>180:
        return None
    for part in path.split('.'):
        if isinstance(value,dict) and part in value:
            value=value[part]
        elif isinstance(value,list) and re.fullmatch('[0-9]{1,6}',part) and int(part)<len(value):
            value=value[int(part)]
        else:
            return None
    return value

def assess(item,state,task,answer):
    """Validate provenance, never infer that a citation proves a research choice."""
    notes=[]
    evidence=[]
    data=item.get('basis',{})
    text=judgment.nonempty
    if 'quote' in data:
        q=data['quote']
        if text(q) and q.strip() in task:
            evidence.append(dict(source='task',quote=q.strip()[:240]))
        else:
            notes.append('题面引文未匹配')
    if 'fact' in data or 'fact_revision' in data:
        key=data.get('fact')
        fact=state.get('auto_memory',{}).get(key) if text(key) else None
        rev=data.get('fact_revision')
        if not fact or type(rev)!=int or rev!=fact['revision']:
            notes.append('事实不存在或已换版')
        elif fact['origin'] not in ('tool','controller') or key.startswith('binding/'):
            notes.append('自报内容或字段登记不能作为独立证据')
        elif key.startswith('table/') and state['lineage'][-1].get('memory_versions',{}).get(key)!=rev:
            notes.append('引用的明细不属于当前候选')
        else:
            evidence.append(dict(source=fact['origin'],key=key,revision=rev,round=fact['round']))
    if not text(data.get('impact')):
        notes.append('未说明预期影响')
    if 'alternative' in data or 'tradeoff' in data:
        alt=data.get('alternative')
        if not text(alt) or alt.strip().casefold()==item['definition'].strip().casefold():
            notes.append('备选与主方案未区分')
        elif not text(data.get('tradeoff')):
            notes.append('未比较备选的代价')
    if 'target' in data or 'selected' in data:
        actual=field(answer,data.get('target'))
        if not isinstance(actual,(str,int,float,bool)):
            notes.append('未找到绑定的交卷标量')
        elif type(actual)!=type(data.get('selected')) or actual!=data['selected']:
            notes.append('选择与交卷字段不符')
    return dict(revision=item['revision'],origin='model',references=evidence,notes=notes)

def _calendar_signals(tree):
    """Recognise the pattern lag(year) -> annual gap test -> applied mask.

    This only demotes a reminder. It does not verify sample membership.
    """
    def column(node):
        while isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='astype':
            node=node.func.value
        if isinstance(node,ast.Subscript) and isinstance(node.value,ast.Name) and isinstance(node.slice,ast.Constant):
            return node.value.id,node.slice.value
    def shift_group(call):
        if not (isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute)
                and call.func.attr=='shift' and not call.keywords
                and (not call.args or (len(call.args)==1 and isinstance(call.args[0],ast.Constant)
                                       and call.args[0].value==1))):
            return None
        source=call.func.value
        if (isinstance(source,ast.Subscript) and isinstance(source.value,ast.Call)
                and isinstance(source.value.func,ast.Attribute) and source.value.func.attr=='groupby'):
            return ast.dump(source.value)
    nodes=list(ast.walk(tree))
    assigned=[n for n in nodes if isinstance(n,ast.Assign) and len(n.targets)==1]
    year_lags={}
    for stmt in assigned:
        group=shift_group(stmt.value)
        dest=column(stmt.targets[0])
        if not group or not dest:
            continue
        source=stmt.value.func.value
        frame=source.value.func.value
        if (isinstance(source.slice,ast.Constant) and source.slice.value in ('year','年份')
                and isinstance(frame,ast.Name) and frame.id==dest[0]):
            year_lags[dest]=(group,stmt.lineno)
    guarded=set()
    for stmt in assigned:
        target=stmt.targets[0]
        if not isinstance(target,ast.Name):
            continue
        for test in ast.walk(stmt.value):
            if not (isinstance(test,ast.Compare) and len(test.ops)==1 and isinstance(test.ops[0],ast.Eq)
                    and isinstance(test.comparators[0],ast.Constant) and test.comparators[0].value==1
                    and isinstance(test.left,ast.BinOp) and isinstance(test.left.op,ast.Sub)):
                continue
            current,prev=column(test.left.left),column(test.left.right)
            if not (current and prev in year_lags and current[0]==prev[0] and current[1] in ('year','年份')):
                continue
            group,start=year_lags[prev]
            if not start<stmt.lineno<=start+20:
                continue
            for node in nodes:
                if not stmt.lineno<getattr(node,'lineno',0)<=stmt.lineno+12:
                    continue
                expr=None
                if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='where' and node.args:
                    expr=node.args[0]
                elif (isinstance(node,ast.Subscript) and isinstance(node.ctx,ast.Store)
                      and isinstance(node.value,ast.Attribute) and node.value.attr=='loc'
                      and isinstance(node.value.value,ast.Name) and node.value.value.id==current[0]
                      and isinstance(node.slice,ast.Tuple) and node.slice.elts):
                    mask=node.slice.elts[0]
                    if isinstance(mask,ast.UnaryOp) and isinstance(mask.op,ast.Invert):
                        expr=mask.operand
                if (expr and not any(isinstance(v,(ast.UnaryOp,ast.BoolOp,ast.BitOr)) for v in ast.walk(expr))
                        and any(isinstance(v,ast.Name) and v.id==target.id for v in ast.walk(expr))):
                    guarded.update(n.lineno for n in nodes if start-8<=getattr(n,'lineno',0)<stmt.lineno
                                   and shift_group(n)==group)
                    break
    return guarded

def positional_lines(code):
    """Position-based shifts can be valid after calendar completion. Flag only."""
    try:
        tree=ast.parse(code)
    except (ValueError,SyntaxError,RecursionError):
        return []
    positions={n.lineno for n in ast.walk(tree) if isinstance(n,ast.Call)
        and isinstance(n.func,ast.Attribute) and n.func.attr in ('shift','diff','pct_change')
        and not any(k.arg=='freq' for k in n.keywords)}
    if not positions:
        return []
    try:
        return sorted(positions-_calendar_signals(tree))[:4]
    except RecursionError:
        return sorted(positions)[:4]

def review(state,task,answer,code,questions):
    records={}
    observation=state['lineage'][-1].get('runtime_evidence',{})
    alerts=evidence_policy.messages(observation)
    for key,item in state.get('research',{}).items():
        if not key.startswith('decision/'):
            continue
        result=assess(item,state,task,answer)
        records[key]=result
        # Older unstructured decisions remain visible in the audit without
        # generating a reminder solely because they predate the new fields.
        if result['notes'] and 'basis' in item:
            alerts.append(key[:64]+' '+'、'.join(result['notes']))
    if 'time' in questions and 'time' not in state['lineage'][-1].get('frame_coverage',[]):
        observed={e['line'] for e in observation.get('events',[]) if e['kind']=='time'}
        lines=[n for n in positional_lines(code) if n not in observed]
        if lines:
            alerts.append(f'代码行 {lines} 按位置取历史值。若要求自然期，请核实同一实体、断档或补齐日历的证据。')
    operations=answer.get('operations')
    unlinked=[]
    if isinstance(operations,list) and any(isinstance(o,dict) and o.get('type')=='outliers'
                                          for o in operations) and 'decision/tails' not in records:
        unlinked.append('tails')
    if state['lineage'][-1].get('changes_vs_previous_output') and 'sample' in questions:
        alerts.append('相对上次输出的行数已变化，核对比较样本及原因。')
    # Repeated unchanged issues stay in the audit, without repeatedly prompting.
    prior=state['lineage'][-2].get('decision_review',{}) if len(state['lineage'])>1 else {}
    fresh=[msg for msg in alerts if msg not in prior.get('alerts',[])]
    state['lineage'][-1]['decision_review']=dict(records=records,alerts=alerts,questions=list(questions),
                                                 unlinked=unlinked,notified=fresh[:4])
    if fresh:
        return dict(alerts=fresh[:4],count=len(fresh),
                    instruction='提示不等于错误。核对后可随 finish.reason 解释；只有确有错误才修订。')
