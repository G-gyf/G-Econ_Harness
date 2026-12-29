"""Review public submission requirements only. Never access grader data."""
import json
import re
import time
from project import catalog, save
from h1 import read
import delivery
import quality
import research
import units
import table_review
from model import APIError

REVIEW = ('请核对交付要求、字段来源、变量定义和未解决的异常。若无具体问题，直接 finish。'
          '若继续，给出 reason 说明问题、修改依据和预期改善。不要为重复确认重写程序。')


def request(agent, context, left, log):
    for attempt,delay in enumerate((2,5,15,30,None)):
        try:
            return agent(context, left())
        except Exception as exc:
            kind = type(exc).__name__
            transient = (kind in ('APIConnectionError','APITimeoutError') or
                         getattr(exc,'status_code',None) in (408,429,500,502,503,504))
            if (not transient or delay is None or left() <= delay+1 or
                    not isinstance(exc,APIError)):
                raise
            log('api_retry', error=kind, delay_s=delay, cause=str(exc) if kind in ('APIConnectionError','APITimeoutError') else '')
            time.sleep(delay)
            if left() <= 0:
                raise
            context['remaining_s'] = int(left())


def source(root, state, action):
    n = action.get('base',state.get('last_trial'))
    if type(n) is not int or not any(x['round']==n for x in state.get('lineage',[])):
        raise ValueError('base must be a successful run_code round')
    return (root/f'trial-{n}'/'output/analysis.py').read_text('utf8')


def expand(root, state, action):
    if action['action']=='restore_code':
        n=action.get('base')
        if type(n) is not int or n not in state.get('candidate_rounds',[]):
            raise ValueError('restore_code requires a recorded candidate base')
        if not intact(root,state,n):
            raise ValueError('candidate changed or missing')
        return dict(action,action='run_code',code=source(root,state,action),datasets=[])
    if action['action'] != 'patch_code':
        return action
    code = source(root,state,action)
    old,new = action.get('old'),action.get('new')
    if not isinstance(old,str) or not old or code.count(old)!=1 or not isinstance(new,str):
        raise ValueError('patch_code requires one unique nonempty old string and string new')
    return dict(action,action='run_code',code=code.replace(old,new,1),datasets=[])


def inspect_result(root,state,base=None,start=None,*,round=None,start_line=None,part='code',query=None):
    """只读历史成功轮。base 默认最近成功轮，part 可选 code/evidence/answer，start 从1起，query 按字面搜索。"""
    if base is not None and round is not None and base!=round:
        raise ValueError('conflicting round numbers')
    if start is not None and start_line is not None and start!=start_line:
        raise ValueError('conflicting line numbers')
    base=base if base is not None else round
    if type(base) is int and base==0:
        base=None
    start=start if start is not None else start_line
    if start is None or (type(start) is int and start==0):
        start=1
    n = base if base is not None else state.get('last_trial')
    if type(start) is not int or start<1:
        raise ValueError('start must be a positive line number')
    names={'code':'analysis.py','evidence':'evidence.md','answer':'answer.json'}
    if not isinstance(part,str) or part not in names:
        raise ValueError('part must be code, evidence or answer')
    if type(n) is not int or not any(entry['round']==n for entry in state.get('lineage',[])):
        raise ValueError('base must be a successful run_code round')
    if query is not None and (not isinstance(query,str) or not query.strip() or len(query)>100):
        raise ValueError('query must be 1 to 100 characters')
    folder=root/f'trial-{n}'/'output'
    file=folder/names[part]
    if not file.is_file() or file.is_symlink() or file.resolve().parent!=folder.resolve():
        raise ValueError('requested file unavailable for this round')
    lines=file.read_text('utf-8-sig').splitlines()
    result=dict(base=n,lines=len(lines),part=part,start=start)
    if query:
        hits=[i for i,l in enumerate(lines,start=1) if i>=start and query.casefold() in l.casefold()]
        result['hits']=len(hits)
        result[part]='\n'.join(f'{i}: {lines[i-1][:270]}' for i in hits[:6])
        if len(hits)>6:
            result['next_start']=hits[6]
    else:
        result[part]='\n'.join(lines[start-1:start+29])[:1800]
    answer=folder/'answer.json'
    if part=='code' and answer.is_file() and not answer.is_symlink():
        result['answer']=answer.read_text('utf-8-sig')[:500]
    return result


def source_policy(task):
    """Only qualify annual history tasks. Respect explicit source exceptions."""
    if not re.search(r'历史观测|回溯|前向填充|后向填充|历史填充|历史插补|最近.{0,12}(?:填充|插补)|历史.{0,8}(?:填充|插补)',task):
        return None
    if not re.search(r'年末|年报|年度|12\s*月\s*31\s*日|12-31',task):
        return None
    return ('先限定来源样本和频率，再按题面方向选取观测。仅指定年度样本时沿用年度范围，'
            '间隔不限只放宽时长。题面另定来源范围或频率时优先遵从并写明依据。')


def frequency_claim(task,evidence):
    """Quote a possible main-result conflict, not a sensitivity check."""
    if not source_policy(task):
        return None
    other=r'季报|季度|半年报|中报|全部报告日|所有报告期|所有报告日|跨频率|各报告期|全部报告期'
    positive=re.sub(r'(?:禁止|不允许|不能|不可|不得|无需|不)(?:使用|采用|含|纳入|包含|包括)?','',task)
    if re.search(r'(?:允许|可用|可取|应取|包括|包含|使用|采用|纳入|来源为|须用|可含|可使用)(?:同证券|历史|合并报表|的|\s)*(?:'+other+r')',positive):
        return None
    sensitivity=False
    for line in evidence.splitlines():
        if line.lstrip().startswith('#'):
            sensitivity=bool(re.search('敏感|稳健|对照|备选',line))
        if sensitivity and not re.search('主口径采用|主结果使用',line):
            continue
        for sentence in re.split(r'[。；;]',line):
            if not re.search('历史|填充|插补|供体|回溯|主口径|来源',sentence):
                continue
            for clause in re.split(r'[，,]|但是?|然而',sentence):
                if re.search('若改|若用|如果|对照|敏感|假如',clause):
                    continue
                # Negation only applies after the verb and within its clause.
                claim=re.split('未采用|不含|不使用|不纳入|不引入|未引入|不考虑|不混用|排除|未使用|不跨|禁止|剔除|不采用|不包括|不允许|未用|不取|未纳入|不可使用',clause)[0]
                hit=re.search(other,claim)
                if hit:
                    start=max(0,sentence.find(claim)+hit.start()-100)
                    return sentence[start:start+210].strip()
    return None


def scope_lines(code):
    """Trace assignment inputs backwards for review, without evaluating user code."""
    import ast
    try:
        tree=ast.parse(code)
    except (SyntaxError,ValueError,RecursionError):
        return []
    raw=code.splitlines()
    defs={}
    priority=[]
    extra=[]
    for node in sorted(ast.walk(tree),key=lambda n:getattr(n,'lineno',0)):
        if isinstance(node,ast.Assign):
            for target in node.targets:
                if isinstance(target,ast.Name):
                    defs.setdefault(target.id,[]).append(node)
        if isinstance(node,ast.Call):
            name=getattr(node.func,'attr',getattr(node.func,'id',''))
            if name in ('merge_asof','merge_ordered','asof','ffill','bfill','shift','rolling','pct_change','interpolate','searchsorted','lag'):
                priority.append(node)
            elif name in ('merge','join','fillna','quantile','clip','transform','groupby'):
                extra.append(node)
        elif isinstance(node,ast.For):
            extra.append(node.iter)
    chosen={}
    queue=[(n,0) for n in (priority[:3]+extra[:2])]
    seen=set()
    while queue and len(chosen)<12:
        node,depth=queue.pop(0)
        if node in seen or depth>7:
            continue
        seen.add(node)
        line=node.lineno
        text=' '.join(s.strip() for s in raw[line-1:node.end_lineno])
        if not isinstance(node,ast.Assign) or re.search(r'\[|\.query|\.between|\.isin|\.notna|\.isna|\.notnull|\.dropna|==|>=|<=',text):
            chosen[line]=text[:190]
        for name in ast.walk(node):
            if isinstance(name,ast.Name) and isinstance(name.ctx,ast.Load):
                prev=next((n for n in reversed(defs.get(name.id,[])) if n.lineno<line),None)
                if prev is not None:
                    queue.append((prev,depth+1))
    return sorted(chosen.items())


def scope_review(task,code):
    if not re.search(r'插补|填充|滞后|同比|滚动|缩尾|分位|标准化|前向|历史观测|回溯|时间匹配|环比|lag\b|rolling|imput|winsor',task,re.I):
        return None
    linked=scope_lines(code)
    operation=r'\.(?:ffill|bfill|fillna|shift|rolling|pct_change|quantile|clip|transform|interpolate)\s*\('
    selection=r'\.loc\[|\.query\(|\.between\(|\.isin\(|\.dt\.(?:year|month|day)|==|>=|<='
    lines=[(n,line.strip()[:125]) for n,line in enumerate(code.splitlines(),1)
           if not line.strip().startswith('#') and re.search(operation+'|'+selection,line)]
    focus=[i for i,(_,line) in enumerate(lines) if re.search(operation,line)]
    indexes=sorted({j for i in focus[:3] for j in range(max(0,i-2),min(len(lines),i+3))})
    nearby=[lines[i] for i in indexes]
    selected=dict(linked)
    for n,line in nearby:
        if len(selected)<16:
            selected.setdefault(n,line)
    return dict(instruction='分别核对来源与目标的时间范围、频率和筛选条件。间隔限制与观测资格分开判断。逐项检查分组、时间间隔及样本外观测是否有依据。代码行仅为线索，必要时 inspect_result。范围不同请在证据说明理由，口径一致无需重算。',
                lines=sorted(selected.items())[:16] if selected else lines[:4])

def source_checks(task, code, notes):
    """Show source excerpts for review, never infer correctness from a mention."""
    refs=set(re.findall(r'[A-Za-z_][A-Za-z_0-9]*',code))
    checks={}
    units={}
    amounts={}
    for file, fields in notes.items():
        for key, item in fields.items():
            if key not in refs:
                continue
            label=item['label']
            name=f'{file}/{key}'
            definition=item.get('definition','')
            scale=re.search(r'单位.{0,8}?[千万亿]',definition)
            if scale:
                units[name]=definition[max(0,scale.start()-48):scale.end()+12]
            if re.search('资产|现金流|负债|利润|收入|成本',task) and re.search('资产|资金|现金|负债|利润|收入|成本',label):
                amounts[name]=label
    if units:
        checks['数量级原文']=dict(list(units.items())[:4])
    if amounts:
        checks['代码涉及的金额字段，核对总额、分项及净额']=dict(list(amounts.items())[:8])
    if re.search('锚点|窗口|填充|滚动',task):
        checks['样本核对']='逐个目标核对来源频率和所需日期。区分单个窗口完整与全期平衡面板，新增筛选须有题面依据。'
    return checks


def revision(root, prior, answer, reason):
    """Compare only with the last complete candidate, including after failed edits."""
    n = prior['round']
    before = read(root/f'trial-{n}/output/answer.json')
    keys = sorted(k for k in before.keys() | answer.keys()
                  if k not in before or k not in answer or before[k] != answer[k]
                  or type(before[k]) is not type(answer[k]))
    def preview(data, key):
        return json.dumps(data[key],ensure_ascii=False)[:96] if key in data else '(无此字段)'
    return dict(previous_round=n, changed_count=len(keys),
                values={k:[preview(before,k),preview(answer,k)] for k in keys[:6]},
                reason=str(reason or '')[:300])


def review(root,state,submission,notes,warnings,conflicts,reason=None):
    out=root/'output'
    if not (out/'answer.json').is_file():
        return None
    try:
        answer=delivery.inspect(out,submission)
    except (OSError,ValueError) as exc:
        return dict(ready=False,issues=[str(exc)[:180]])
    issues=list(conflicts)
    evidence=(out/'evidence.md').read_text('utf8')
    code=(out/'analysis.py').read_text('utf8')
    tokens=quality.field_literals(code)
    labels={f'{file}/{k}':v['label'] for file,fields in notes.items()
            for k,v in fields.items() if k in tokens}
    task=(root/'TASK.md').read_text('utf8')
    targets={f'{file}/{k}':v['label'] for file,fields in notes.items()
             for k,v in fields.items() if len(v['label'])>=2 and v['label'] in task and k not in tokens}
    prior=state.get('candidate',{})
    old=prior.get('fields',{})
    removed=sorted(old.keys()-labels.keys()) if old else []
    added=sorted(labels.keys()-old.keys()) if old else []
    changed=sorted(set(removed+added))
    brief=dict(ready=not issues,issues=issues[:5],warnings=warnings[:3],
               answer=json.dumps(answer,ensure_ascii=False)[:450],
               fields={k:labels.get(k,old.get(k)) for k in (changed or sorted(labels))[:16]},
               removed=removed[:12],added=added[:12],round=state['rounds'])
    tables=table_review.check(out,task,code)
    if tables:
        brief['table_review']=tables
        if state.get('lineage'):
            state['lineage'][-1]['table_review']=tables
    registry=research.dictionary_conflicts(state,notes,tokens,evidence)
    if registry:
        brief['registry_conflicts']=registry[:4]
        brief['registry_instruction']=('核对登记与取数。若字段已改，更新 research 并在 finish.reason 明确写“由旧字段更正为新字段”，勿凭提示改值。')
    unit_review=units.review(notes,tokens,evidence)
    if unit_review:
        ordered=sorted(unit_review,key=lambda k:'conflict' not in unit_review[k])
        brief['unit_review']={k:unit_review[k] for k in ordered[:6]}
    checks=source_checks(task,code,notes)
    discrepancies=quality.definition_checks(notes,task,code,evidence)
    if discrepancies:
        brief['definition_checks']=discrepancies
    dictionaries={k:v for k,v in answer.items() if isinstance(v,str) and v in notes}
    if dictionaries:
        checks['文件角色']=dict(fields=dictionaries,instruction='这些文件是字段说明，请核对任务要求的是说明文件还是实际数据表。')
    if checks:
        brief['source_checks']=checks
    if targets:
        brief['source_check']='题面提到的字典字段未见代码引用，请对照实际采用字段和原始定义核实。'
        brief['task_labels_not_referenced']=dict(list(targets.items())[:8])
    if issues:
        return brief
    brief['instruction']=REVIEW
    scope=scope_review(task,code)
    if scope:
        if re.search('填充|插补|历史观测|回溯',task):
            claims=[line.strip()[:200] for line in evidence.splitlines()
                    if re.search('历史|来源|供体|源样本|取值范围',line)
                    and re.search('年|季|月|报告期|频率|全表',line)]
            if claims:
                scope['reported_sources']=claims[:3]
            claim=frequency_claim(task,evidence)
            if claim:
                scope['frequency_review']=claim
                brief['source_decision']=('主结果可能扩大历史来源。'+source_policy(task)+
                    '核对最终采用的分支。若仅对照或确有授权，finish.reason 说明依据，否则修正主结果。')
        brief['scope_check']=scope
    if changed:
        brief['verify']='引用字段发生变化，按字典核对新旧含义和变更依据。'
    item=dict(round=state['rounds'],fields=labels,artifacts=catalog(out),unit_review=unit_review)
    if brief.get('source_decision') and state.get('lineage'):
        state['lineage'][-1]['source_review']=dict(claim=scope['frequency_review'])
    concern=bool(tables or brief.get('source_decision') or registry or warnings or discrepancies or targets or
                 any('conflict' in value or value.get('uncertain') for value in unit_review.values()))
    if tables:
        brief['instruction']='优先核对导出文件与计算结果。若发现数值被截断，请修改导出代码并复算。'
    if not concern:
        brief['instruction']='核对交付及关键定义。无具体疑点直接 finish，不为润色重算。'
    if state.get('lineage'):
        record=state['lineage'][-1]
        record['observed_fields']=research.observed_fields(out,labels)
        record.update(field_references=labels,unit_review=unit_review,registry_conflicts=registry,
                      declared_reason=str(reason or '').strip()[:300])
    if prior:
        comparison=revision(root,prior,answer,reason)
        comparison.update(removed=removed[:12],added=added[:12])
        comparison['reason']=comparison['reason'].strip()
        if comparison['changed_count'] or changed:
            comparison['reason_source']='action' if comparison['reason'] else 'missing'
        brief['revision']=item['revision']=comparison
        if comparison['changed_count']:
            brief['verify']='答案变化按旧值、新值排列。对照原始定义及筛选条件确认变更依据。若新版本引入无依据的限制或扩大样本，可 restore_code 恢复上一候选。'
        if comparison.get('reason_source')=='missing':
            brief['verify']=brief.get('verify','')+' 本次未写明修订理由，请在 finish 的 reason 补充实际依据。'
        if state.get('lineage'):
            state['lineage'][-1]['candidate_revision']=comparison
    brief['_pending_candidate']=item
    return brief


def commit_candidate(root,state,brief):
    """Publish the snapshot only after all hard checks, including automated audit."""
    item=brief.pop('_pending_candidate',None)
    if not item or not brief.get('ready'):
        return
    if item['artifacts']!=catalog(root/f"trial-{state['rounds']}"/'output'):
        raise ValueError('candidate changed before checkpoint')
    item['review']={k:brief[k] for k in ('warnings','automatic_checks','policy_review','decision_review','issues','must_address') if k in brief}
    manifest=root/f"candidate-{state['rounds']}.json"
    save(manifest.with_suffix('.tmp'),item)
    manifest.with_suffix('.tmp').replace(manifest)
    state['candidate']=item
    state.setdefault('candidate_rounds',[]).append(state['rounds'])


def intact(root,state,n):
    try:
        item=read(root/f'candidate-{n}.json')
        entry=next(x for x in state['lineage'] if x['round']==n)
        out=root/f'trial-{n}'/'output'
        return (item['round']==n and not out.is_symlink()
                and not any(p.is_symlink() for p in out.rglob('*'))
                and item['artifacts']==entry['artifacts']==catalog(out))
    except (OSError,KeyError,TypeError,ValueError,StopIteration):
        return False


def recovery(root,state):
    """Expose a verified fallback for inspection. Never promote a stopped run."""
    for n in reversed(state.get('candidate_rounds',[])):
        if intact(root,state,n):
            item=read(root/f'candidate-{n}.json')
            return dict(round=n,path=f'trial-{n}/output',status='needs_review',
                        stopped=state['status'],review=item.get('review',{}),
                        pending=state.get('unresolved_cause') or state.get('reason') or
                            (state.get('completion_review') or {}).get('issues',[]))


def finish_reason(root,state,reason):
    """Only the last ready candidate can receive a deferred explanation."""
    item=state.get('candidate') or {}
    rev=item.get('revision') or {}
    if rev.get('reason_source')!='missing' or not isinstance(reason,str) or not reason.strip():
        return
    if not state.get('lineage') or state['lineage'][-1]['round']!=item['round']:
        return
    rev.update(reason=reason.strip()[:300],reason_source='finish',reason_round=state['rounds'])
    state['lineage'][-1]['candidate_revision']=rev
    manifest=root/f"candidate-{item['round']}.json"
    save(manifest.with_suffix('.tmp'),item)
    manifest.with_suffix('.tmp').replace(manifest)
    return rev
