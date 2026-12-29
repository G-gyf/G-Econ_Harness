"""Diagnostics shared by named datasets and user-supplied data frames."""
import samples

STAGES=('history','candidate','final','estimated')

def sample_flow(frames,keys,reasons=None,year=None):
    """Pass pandas frames in stage order. Keys must have the same grain."""
    if len(frames)<2 or list(frames)!=[s for s in STAGES if s in frames]:
        raise ValueError('需依次提供至少两个阶段 history/candidate/final/estimated，同粒度主键')
    stages={}
    previous=None
    for name,frame in frames.items():
        ids,stats=samples.members(frame,keys)
        if not samples.clean(stats) or not ids:
            raise ValueError(name+' 主键缺失、重复或空样本，不能比较')
        if year:
            if year not in keys or len(keys)<2:raise ValueError('年度和实体均须属于主键')
            import pandas as pd
            years=pd.to_numeric(frame[year],errors='raise')
            if not years.between(1,9999).all() or (years%1!=0).any():raise ValueError('年度无效')
            entity=[k for k in keys if k!=year]
            ordered=frame[entity].copy()
            ordered[year]=years.astype(int)
            if ordered.duplicated(entity+[year]).any():raise ValueError('年度规范化后重复')
            panel=ordered.sort_values(entity+[year]).groupby(entity,observed=True)[year]
            stats.update(entities=panel.ngroups,gaps=int((panel.diff()>1).sum()))
        if previous is not None:
            stats.update(added=len(ids-previous),removed=len(previous-ids),
                         reason=str((reasons or {}).get(name,'')).strip()[:240])
        stages[name]=stats
        previous=ids
    risks=[k for k,s in stages.items() if s.get('added') or (s.get('removed') and not s.get('reason'))]
    return dict(stages=stages,review=risks,level='WARN' if risks else 'PASS')

def audit_stages(root,stages,keys,reasons=None,year=None):
    """stages 是按 history,candidate,final,estimated 排列的具名数据集映射，keys 为主键列表，reasons 逐阶段说明筛选，year 可选。"""
    import pipeline
    if not isinstance(stages,dict) or not set(stages)<=set(STAGES):raise ValueError('阶段名无效')
    return sample_flow({k:pipeline.fetch(root,v) for k,v in stages.items()},keys,reasons,year)

def diagnose(frame,columns,bounds=None):
    import pandas as pd
    import numpy as np
    if not isinstance(columns,list) or not 1<=len(columns)<=24:raise ValueError('提供1至24个字段')
    if bounds is not None:
        lo,hi=bounds
        if not 0<=lo<hi<=1:raise ValueError('分位数范围无效')
    facts={}
    for c in columns:
        x=pd.to_numeric(frame[c],errors='coerce').replace([np.inf,-np.inf],np.nan).dropna().astype(float)
        if x.empty:raise ValueError('无有效数值 '+c)
        item=dict(valid=len(x),missing=int(frame[c].isna().sum()),invalid=int(frame[c].notna().sum()-len(x)),
                  quantiles=x.quantile([0,.01,.25,.5,.75,.99,1]).tolist(),mean=float(x.mean()))
        if bounds is not None:
            limits=x.quantile([lo,hi]).tolist()
            alt=x.clip(*limits)
            item['comparison']=dict(bounds=list(bounds),limits=limits,changed=int((x!=alt).sum()),
                                    mean=float(alt.mean()),rows=len(alt))
        facts[c]=item
    return dict(level='WARN' if any(v['invalid'] for v in facts.values()) else 'PASS',diagnosis=facts)

def diagnose_values(root,columns,file=None,source=None,sheet=0,bounds=None):
    """列出 columns 的有效数、异常和分布。file 或具名 source 二选一。可选 bounds=[下分位,上分位] 对照均值，不改数据。"""
    import data_tools,pipeline
    if bool(file)==bool(source):raise ValueError('仅选一种数据来源')
    data=pipeline.fetch(root,source) if source else data_tools.frame(root,file,sheet)[0]
    return diagnose(data,columns,bounds)

def normalize(action):
    if action.get('action')=='execute_plan' and isinstance(action.get('steps'),dict):
        step=action['steps']
        if isinstance(step.get('tool'),str) and set(step)<=set(('tool','args','id')):
            return dict(action,steps=[step])
    return action

def register(state,step,result):
    import auto_audit
    key='diagnostic/'+step['tool']+'/'+str(state['rounds'])+'/'+str(len(state.get('diagnostics',[])))
    rev=auto_audit.remember(state,key,dict(args=step.get('args',{}),result=result.copy()),'tool')
    state.setdefault('diagnostics',[]).append(dict(key=key,revision=rev,level=result['level']))
    result.update(fact=key,fact_revision=rev)

def inspect_stages(root,state,checks):
    import auto_audit,json,pandas as pd
    out=root/'output'
    spec=out/'sample_stages.json'
    if not spec.exists():return
    try:
        if spec.is_symlink() or spec.stat().st_size>32768:raise ValueError('阶段清单无效')
        meta=json.loads(spec.read_text('utf-8-sig'))
        frames={}
        for k,v in meta['stages'].items():
            p=out/v
            if k not in STAGES or p.parent!=out or p.is_symlink() or p.suffix!='.csv' or p.stat().st_size>16000000:
                raise ValueError('仅支持输出目录内的阶段 CSV，单表不超过16 MB')
            frames[k]=pd.read_csv(p,dtype=str,usecols=meta['keys'],keep_default_na=False)
        result=sample_flow(frames,meta['keys'],meta.get('reasons'),meta.get('year'))
        if result['review']:result['reason']='核查新增观测或缺少删除依据的阶段 '+str(result['review'])
    except (ValueError,KeyError,AttributeError,TypeError,OSError,OverflowError,RecursionError) as exc:
        result=dict(level='WARN',reason='阶段证据不可核验 '+str(exc)[:150])
    checks.append(auto_audit.record(state,'sample_stages',result))

def track(state,checks,brief):
    issues=[]
    latest={}
    for d in state.get('diagnostics',[]):
        row=state['auto_memory'][d['key']]['value']
        if 'stages' in row['result']:
            latest[tuple(row['args'].get('keys',()))]=row['result']
    for check in list(checks)+[dict(check='audit_stages',result=r) for r in latest.values()]:
        r=check['result']
        if r['level'] not in ('WARN','FAIL'):continue
        name=check['check']
        high=(name=='final_membership' and r.get('rows',0)>0) or name in ('sample_stages','audit_stages','keys','rows')
        meaning=r.get('reason') or r.get('message') or name
        if name=='identity':
            counts=r.get('counts',{})
            conflicts={k:counts[k] for k in ('unavailable_history','identity_change','unverified_current','duplicate_key_rows')
                       if counts.get(k,0)>0}
            if conflicts:
                high=True
                meaning='逐年核验跨期身份，缺记录不能直接删行 '+str(conflicts)
        if name=='audit_stages':
            meaning='核查成员增加或缺少筛选依据的阶段 '+str(r.get('review'))
        risk='block' if r['level']=='FAIL' else 'high' if high else 'notice'
        issues.append(dict(id=f"{state['rounds']}-{len(issues)+1}",check=name,risk=risk,
                           reason=str(meaning)[:240],
                           status='open',round=state['rounds']))
    for key,entry in state.get('research',{}).items():
        if not entry.get('major') or not key.startswith('decision/'):continue
        basis=entry.get('basis',{})
        fact=state.get('auto_memory',{}).get(basis.get('fact')) if isinstance(basis.get('fact'),str) else None
        backed=(fact and fact['origin'] in ('tool','controller') and type(basis.get('fact_revision')) is int and
                fact['revision']==basis.get('fact_revision') and
                ((basis['fact'].startswith('diagnostic/') and fact['value']['result']['level']=='PASS') or
                 (basis['fact'].startswith('table/') and
                  state['lineage'][-1].get('memory_versions',{}).get(basis['fact'])==fact['revision'])))
        if not backed or not all(str(basis.get(x) or '').strip() for x in ('impact','alternative','tradeoff')):
            issues.append(dict(id=f"{state['rounds']}-{len(issues)+1}",check=key,risk='high',
                          reason='补充实测依据、备选方案与影响，明确指定时说明约束',status='open',round=state['rounds']))
    passed={c['check'] for c in checks if c['result']['level']=='PASS'}
    for old in reversed(state['lineage'][:-1]):
        if 'issues' not in old:continue
        for previous in old['issues']:
            if previous['risk']!='high' or previous['status']!='open':continue
            key=previous['check']
            if key in passed and not any(i['check']==key for i in issues):
                previous.update(status='rechecked',recheck_round=state['rounds'])
            elif any(i['check']==key and i['risk']=='high' for i in issues):
                previous.update(status='repeated',recheck_round=state['rounds'])
            elif key in ('sample_stages','final_membership','identity'):
                issues.append(dict(previous,id=f"{state['rounds']}-{len(issues)+1}",round=state['rounds'],
                                   reason='上版问题缺少本版复核证据 '+previous['reason'][:160]))
                previous.update(status='carried',recheck_round=state['rounds'])
            else:
                previous.update(status='superseded',recheck_round=state['rounds'])
        break
    state['lineage'][-1]['issues']=issues
    high=[i for i in issues if i['risk']=='high']
    if high:
        brief['must_address']=high
        brief['instruction']='修正后复算，或逐项在 finish.responses 中按问题 id 提交 {evidence:具体核查证据,reason:保留理由}，不得直接删行。'

def respond(state,action):
    replies=action.get('responses',{})
    answers=[]
    for item in state['lineage'][-1].get('issues',[]):
        if item['risk']=='block':raise ValueError('确定矛盾必须复算')
        if item['risk']!='high':continue
        r=replies.get(item['id']) if isinstance(replies,dict) else None
        if not isinstance(r,dict) or not all(isinstance(r.get(k),str) and len(r[k].strip())>=6 for k in ('reason','evidence')):
            raise ValueError('高风险待回应 '+item['id']+'，需具体 evidence 和 reason 或修正后复算')
        answers.append((item,{k:r[k][:600] for k in ('reason','evidence')}))
    for item,reply in answers:item.update(status='explained',response=reply)

def context(state):
    line=state.get('lineage',[])
    return dict(stage=state.get('stage'),last_trial=state.get('last_trial'),
                recipes=list(state.get('recipes',{}))[-8:],
                candidates=state.get('candidate_rounds',[])[-3:],
                diagnostics=state.get('diagnostics',[])[-3:],
                outstanding=[i['id'] for i in (line[-1].get('issues',[]) if line else [])
                             if i['status']=='open' and i['risk']!='notice'])

def recipe(state,name,steps,scope):
    import re,hashlib
    if not isinstance(name,str) or not re.fullmatch(r'[\w-]{1,60}',name) or scope not in ('temporary','candidate'):
        raise ValueError('工具组合名称或范围无效')
    if not isinstance(steps,list) or not 1<=len(steps)<=12 or not all(isinstance(k,str) for k in steps):
        raise ValueError('需要工具名序列')
    history=state.get('tool_sequence',[])
    if not any(history[i:i+len(steps)]==steps for i in range(len(history))):
        raise ValueError('仅登记已运行成功的组合')
    safe=set(steps)<={'inventory','headers','profile','sheets','fields'}
    rec=dict(name=name,steps=steps,risk='low' if safe else 'high',
             fingerprint=hashlib.sha256('\n'.join(steps).encode()).hexdigest(),
             status='temporary' if scope=='temporary' else 'validated' if safe else 'pending_independent_and_human_review')
    library=state.setdefault('recipes',{})
    if name in library and library[name]['fingerprint']!=rec['fingerprint']:
        raise ValueError('同名工具定义冲突')
    library[name]=rec
    return dict(recipe=rec)

