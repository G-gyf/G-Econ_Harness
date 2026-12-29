"""Course8 batch resume. Archive network-failed tasks, then continue the batch.

Reset rules mirror econ_resume: archive to attempts/<id>/<NNN>, never delete.
Never archive running tasks or submitted answers. Retry only on explicit selection.
New v2.5 batches pin this controller as part of their execution fingerprints.
"""
from pathlib import Path
import hashlib,json,re,time,subprocess
from collections import Counter
import modules_runner as m
import menu_ui as ui
import course8_increment as inc
import course8_versions as versions
from course8_versions import atomic_put as atomic_summary

RESULTS=m.RESULTS

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def put(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),'utf8')

def home_of(agent,name):
    if agent not in ('WorkBuddy','EconHarness','DeepSeek') or not re.fullmatch('[a-zA-Z0-9_-]{1,60}',name):
        raise ValueError('模型或批次名无效')
    home=RESULTS/agent/name
    if home.resolve().parent!=(RESULTS/agent).resolve():raise ValueError('批次路径异常')
    if not home.is_dir():raise ValueError('未找到批次 '+agent+'/'+name)
    return home

def check_name(agent,name):
    ui.name(name)
    # Do not accidentally recreate an archived source as an empty paid batch.
    if agent in ('DeepSeek','WorkBuddy') and name.lower().replace('-','_') in ('pilot_5','pilot_6_fill','pilot_6'):
        if (RESULTS/agent/'pilot_6/history/origins.json').is_file() and name.lower()!='pilot_6':
            raise ValueError('本轮已统一归档，请输入 pilot_6')


def frozen(home):
    batch=m.read(home/'batch.json')
    versions.check(batch,m.hashes(batch['agent']),full=True)
    return batch

def reason(k,rec,d):
    ex=rec.get('execution')
    if ex in ('running','completed') or (d/'output'/'answer.json').exists():return None
    if rec.get('failure_type')=='network':return 'network'
    return None

def failed_without_delivery(rec):
    return (rec.get('execution') in ('timeout','failed','error','no_answer')
            and rec.get('failure_type') not in ('network','api','infrastructure','grading_error'))

def accepted_delivery(k,folder,rec):
    if rec.get('execution') not in m.delivery.CHECK_DELIVERY or not (folder/'objective.json').is_file():
        return False
    score=m.read(folder/'objective.json')
    proof=score.get('delivery') or {}
    return bool(proof.get('accepted') and m.delivery.assess(k,folder/'output',rec,score)==proof)


def status(agent,name):
    home=home_of(agent,name)
    batch=frozen(home)
    if batch['agent']!=agent or len(set(batch['ids']))!=len(batch['ids']) or any(k not in m.tasks for k in batch['ids']):
        raise ValueError('批次模型或题号异常')
    inc.verify(home,batch)
    plan={'skip':[],'reset':[],'run':[],'blocked':[]}
    for k in batch['ids']:
        d=home/k
        rp=d/'run.json'
        if d.is_symlink() or d.resolve().parent!=home.resolve():raise ValueError('异常题目路径')
        if not d.exists():
            if k in batch.get('inherited',{}):raise ValueError(k+' 缺少继承记录')
            plan['run'].append(k);continue
        if not rp.is_file():raise ValueError(k+' 已有目录但缺少运行记录')
        rec=json.loads(rp.read_text('utf-8-sig'))
        if rec.get('id')!=k or rec.get('agent')!=agent:raise ValueError(k+' 记录不匹配')
        if k in batch.get('inherited',{}) or rec.get('execution')=='completed' or accepted_delivery(k,d,rec):
            plan['skip'].append(k);continue
        why=reason(k,rec,d)
        (plan['reset'] if why else plan['blocked']).append((k,why) if why else (k,rec.get('execution')))
    return home,batch,plan

def archive(home,k,why):
    d=home/k
    rec=json.loads((d/'run.json').read_text('utf-8-sig'))
    if rec.get('id')!=k or reason(k,rec,d)!=why or why is None:raise ValueError('状态已变化 '+k)
    parent=home/'attempts'/k
    if parent.resolve()!=home.resolve()/'attempts'/k:raise ValueError('归档路径异常')
    parent.mkdir(parents=True,exist_ok=True)
    dest=parent/f"{1+max((int(x.name) for x in parent.iterdir() if x.name.isdigit()),default=0):03}"
    d.rename(dest)
    put(dest/'attempt.json',dict(reason=why,id=k,run_sha256=sha(dest/'run.json'),archived_at=time.time()))
    return dest

def start(agent,name):
    check_name(agent,name)
    home=RESULTS/agent/name
    if home.exists():
        saved=m.read(home/'batch.json')
        if (saved.get('agent')==agent and saved.get('ids') and
                set(saved['ids'])==set(saved.get('inherited',{}))|set(saved.get('submitted',{}))):
            # A sealed, fully scored batch needs no execution. Never unlock it for retries.
            rows=report(home,saved,save=False,display=False)
            if all(r['objective_pct'] is not None for r in rows):
                print(ui.label(agent),name,'已全部计分',len(rows),'题，无待运行题目')
                if versions.needs_update(saved,m.hashes(agent)):
                    print('评分规则已更新，请用操作 5 原批复评')
                return
        _,batch,plan=status(agent,name)
        ui.section(f'{ui.label(agent)}  ·  {name}  ·  {len(batch["ids"])} 题')
        print('已完成',len(plan['skip']),'题','· 继承',len(batch.get('inherited',{})),'题')
        if plan['reset']:print('可重试',ui.ids(k for k,_ in plan['reset']))
        if plan['run']:print('未启动',ui.ids(plan['run']))
        if plan['blocked']:
            print('暂不运行',ui.ids(k for k,_ in plan['blocked']))
            if any(state=='running' for _,state in plan['blocked']):return
        if versions.needs_update(batch,m.hashes(agent)):
            print('评分版本或指纹不一致，不能跨版本续跑。请先用操作 5 复评。')
            return
        if not plan['reset'] and not plan['run']:
            print('无待运行题目')
            return
        retry=False
        if plan['reset']:
            choice=ui.ask('续跑范围',{'1':'重试网络故障题并继续','2':'仅未启动题','3':'仅重试网络故障题'})
            if not choice:return
            if choice not in ('1','2','3'):raise ValueError('续跑选项无效')
            retry='only' if choice=='3' else choice=='1'
        return resume(agent,name,retry,expected=(batch,plan))

    for sibling in home.parent.glob('*'):
        if sibling.name.lower().replace('-','_')==name.lower().replace('-','_'):
            print('相似批次',sibling.name,'· 新建',name)
    ui.tasks(m.tasks)
    ids=m.select(input('题号  1,6,17-24 或 ALL > '))
    if not ids:raise ValueError('未选题')
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        for k in ids:m.prepare(k,Path(tmp)/k)
    ui.section(f'{ui.label(agent)}  ·  {name}  ·  {len(ids)} 题')
    batch=dict(agent=agent,ids=ids,version=m.VERSION,hashes=m.hashes(agent))
    versions.initialize(batch)
    execute(home,batch,ids,{},None)


def resume(agent,name,retry=True,expected=None,*,confirmed=False):
    home,batch,plan=status(agent,name)
    if expected is not None and expected!=(batch,plan):raise ValueError('批次状态已变化，请重新选择')
    if any(state=='running' for _,state in plan['blocked']):raise ValueError('仍在运行或已有答卷需核查 '+str(plan['blocked']))
    retries=dict(plan['reset']) if retry else {}
    todo=[k for k in batch['ids'] if (retry!='only' and k in plan['run']) or k in retries]
    if not todo:
        print('本次没有待运行题。');return
    execute(home,batch,todo,retries,plan,confirmed=confirmed)


def execute(home,batch,todo,retries,plan,*,confirmed=False):
    agent=batch['agent']
    check_scoring(home,batch)
    if set(todo)&set(batch.get('inherited',{})):raise ValueError('继承题不可重复执行')
    if not confirmed:
        print('本次运行',ui.ids(todo),'· 每题 2400 秒')
        if retries:print('重试题归档后重新计费')
        if not ui.run_prompt():return
    if plan is not None:
        if status(agent,home.name)[1:]!=(batch,plan):raise ValueError('批次状态已改变，请重新查看')
    if plan is None:
        if m.hashes(agent)!=batch['hashes']:raise ValueError('题包或代码已变化')
        home.mkdir(parents=True,exist_ok=False)
        if 'contracts' in batch:batch['source_code']=versions.snapshot_code(home,batch['hashes'])
        put(home/'batch.json',batch)
    with versions.writing(home):
        if plan is not None and status(agent,home.name)[1:]!=(batch,plan):
            raise ValueError('批次状态已改变，请重新查看')
        return run_tasks(home,batch,todo,retries)


def check_scoring(home,batch):
    expected=batch.get('scoring',{}).get('version') or batch.get('version')
    if expected!=m.VERSION or versions.needs_update(batch,m.hashes(batch['agent'])):
        raise ValueError('评分版本或指纹不一致，不能跨版本续跑，原成绩保持不变')
    for k in batch['ids']:
        op=home/k/'objective.json'
        if op.is_file():
            score=m.read(op)
            if (score.get('version') or score.get('subtotal') is not None) and score.get('version')!=expected:
                raise ValueError(k+' 评分版本与批次不一致，不能续跑')

def run_tasks(home,batch,todo,retries):
    import headless,workbuddy,econ
    agent=batch['agent']
    frozen=m.hashes(agent)
    versions.check(batch,frozen)
    check_scoring(home,batch)
    if versions.needs_update(batch,frozen):raise ValueError('评分规则已变化，请重新进入')
    args={'DeepSeek':lambda:headless.preflight('DeepSeek'),'WorkBuddy':workbuddy.preflight,'EconHarness':econ.preflight}[agent]()
    if agent=='EconHarness':m.network_check()
    streak=0
    previous=None
    try:
        for k in todo:
            if m.hashes(agent)!=frozen:raise ValueError('批内版本已变化')
            if 'contracts' in batch and batch['contracts'][k]!=versions.contract(k):
                raise m.BatchIntegrityError(k+' 题包指纹变化')
            if k in retries:print('归档',archive(home,k,retries[k]),flush=True)
            try:
                rec=m.run_one(k,home,agent,args)
            except (m.BatchIntegrityError,MemoryError,OSError):
                raise
            except Exception as exc:
                # Fallback for failures outside the model adapter. Storage and integrity faults propagate.
                folder=home/k
                folder.mkdir(exist_ok=True)
                path=folder/'run.json'
                rec=m.read(path) if path.exists() else dict(id=k,agent=agent)
                rec.update(execution='timeout' if isinstance(exc,subprocess.TimeoutExpired) else 'error',
                           detail=type(exc).__name__+': '+str(exc)[:160])
                put(path,rec)
            versions.seal(home,batch,k)
            state=rec['execution']
            if state in ('running','interrupted'):break
            accepted=accepted_delivery(k,home/k,rec)
            if state!='completed':
                print(k,DELIVERED[state] if accepted else STATES.get(state,state),flush=True)
            kind=rec.get('failure_type')
            if kind in ('auth','billing','configuration'):raise RuntimeError('服务配置或账户异常')
            if not accepted and state in ('failed','error') and kind in ('network','api',None,''):
                signature=(kind,rec.get('exit_code'),rec.get('detail','').split(':')[0])
                streak=streak+1 if previous==signature else 1
                previous=signature
                if streak>=3:
                    print('连续三次同类服务或进程错误，暂停批次')
                    break
            else:
                streak=0
                previous=None
    finally:
        report(home,batch)

DELIVERED={'timeout':'按时交付·超时','failed':'按时交付·异常退出'}
STATES={'completed':'完成','timeout':'超时','not_started':'未启动','no_answer':'无答卷',
        'interrupted':'中断','running':'运行中','failed':'失败','error':'异常','review':'待核'}

TAGS={'limited':'执行限分','needs_review':'诊断待复核','minor':'轻微异常',
      'sensitivity':'样本敏感','derived':'派生列差异','grading_error':'评分失败'}

def audit_info(score):
    info=score.get('process') or {}
    prior=info.get('gate291') or {}
    gate=info.get('gate292') or {}
    columns=gate.get('columns',{})
    limits={**prior.get('limits',{}),**gate.get('limits',{})}
    sample=prior.get('sensitivity',{})
    return dict(limited=bool(limits),limits=limits,columns=columns,
                needs_review=bool(gate.get('needs_review') or score.get('status')=='review'
                                  or (not gate and 'unresolved_input' in prior.get('review',[]))),
                minor=any(v.get('level')=='minor' for v in columns.values()),
                sensitivity='sample_sensitivity' in prior.get('review',[]),
                sign_flips=sample.get('sign_flips',[]),partial=sample.get('partial',False),
                derived=any((info.get('derived') or {}).values()),
                grading_error=score.get('status')=='scoring_error')

def report(home,batch,save=True,regrade=False,snapshot=None,display=True,*,engine=None):
    import course8_review
    if snapshot is not None and regrade:raise ValueError('不可在复核中覆盖原卷')
    inc.verify(home,batch)
    rows=[]
    if display:
        mode={'consolidated':'统一测评','incremental':'增量测评'}.get(batch.get('mode'),'常规测评')
        ui.section(f"{ui.label(batch['agent'])}  ·  {home.name}  ·  {mode}")
        if batch.get('source_batch'):print('来源批次',batch['source_batch'])
        print('  题号 来源    折百  状态')
    dest=home/'offline'/str(time.time_ns()) if regrade else (snapshot or home)
    if regrade:dest.mkdir(parents=True,exist_ok=False)
    for k in batch['ids']:
        if k not in m.tasks:raise ValueError('批次题号异常')
        folder=home/k
        if folder.resolve().parent!=home.resolve():raise ValueError('异常题目目录')
        rp=folder/'run.json'
        op=folder/'objective.json' if dest==home else dest/(k+'.json')
        try:
            rec=m.read(rp) if rp.exists() else {}
            if regrade and (folder/'output/answer.json').is_file() and rec.get('execution')!='running':
                score=m.regrade_saved(k,folder/'output',rec,engine=engine)
                put(dest/(k+'.json'),score)
            else:
                score=course8_review.effective(home,k,op) if op.exists() and not regrade else {}
        except (ValueError,OSError) as err:
            rec={'execution':'review'}
            score={'status':'review','detail':str(err)[:160]}
        state=rec.get('execution','not_started')
        grade='incomplete' if score.get('missing') else score.get('status','ungraded')
        pct=None
        delivery=score.get('delivery') or {}
        timely=False
        if state in m.delivery.CHECK_DELIVERY and delivery.get('accepted'):
            current=m.delivery.assess(k,folder/'output',rec,score)
            timely=current==delivery
            if not timely:grade='review'
        eligible=state=='completed' or timely
        if eligible and grade=='draft' and score.get('maximum') and score.get('subtotal') is not None:
            pct=100*score['subtotal']/score['maximum']
        row=dict(id=k,execution=state,grading=grade,version=score.get('version'),
                 seconds=rec.get('elapsed_s'),objective_pct=pct,format=score.get('format_score'),
                 failure=rec.get('failure_type'),pending=score.get('pending'),missing=score.get('missing'),
                 detail=score.get('detail') or rec.get('detail'))
        zero=not eligible and failed_without_delivery(rec) and grade not in ('review','grading_error','scoring_error')
        if zero:
            pct=0.0
            row.update(objective_pct=pct,grading='execution_zero')
        n=int(k[1:])
        row.update(eligible=eligible,delivery=delivery or None,diagnostics=score.get('diagnostics',[]),
                   inherited=k in batch.get('inherited',{}),lineage=rec.get('lineage',[]))
        row['module']=7 if n==30 else 1+(n-1)%8
        row['format_max']=3
        row['reproduction']=score.get('reproduction')
        row['total']=score.get('total')
        row['seconds']=rec.get('elapsed_s')
        row['retryable']=bool(reason(k,rec,folder)) if state!='completed' else False
        row['task_form']=score.get('task_form')
        row['upstream']=score.get('process',{}).get('upstream')
        row['parts']=score.get('points',{})
        row['audit']=audit_info(score)
        row['review_decision']=score.get('review_decision')
        row['provisional_pct']=None
        if (eligible and grade=='review' and score.get('process',{}).get('submission_hash')
                and score.get('subtotal') is not None and score.get('maximum')):
            row['provisional_pct']=100*score['subtotal']/score['maximum']
        rows.append(row)
        if display:
            label='继承' if row['inherited'] else '本批'
            status=DELIVERED[state] if timely else STATES.get(state,state)
            if eligible and grade!='draft':status='缺件' if grade=='incomplete' else '待核'
            value=ui.number(pct) if row['provisional_pct'] is None else '试算 '+ui.number(row['provisional_pct'])
            issue=score.get('pending') or score.get('missing') or row['diagnostics']
            if issue and not score.get('pending') and not score.get('missing'):
                issue=[s.replace('按所交成员核验，缩尾声明与明细未完全吻合','缩尾不符')
                       .replace('全期资格不符，存在缺年或多余年份','面板年份不全')
                       .replace('关键变量全列与参考不符','整列不符') for s in issue]
            if state in m.delivery.CHECK_DELIVERY and not timely and delivery:issue=[delivery.get('reason') or '未核实按时交付']
            tags=' '.join(title for key,title in TAGS.items() if row['audit'][key])
            print(f"  {k}  {label}  {value:>6}  {status}",tags,ui.ids(issue) if issue else '')
    valid=[r['objective_pct'] for r in rows if r['objective_pct'] is not None]
    versions={r['version'] for r in rows if r['objective_pct'] is not None and r['eligible']}
    avg=sum(valid)/len(valid) if valid and len(versions)<=1 else None
    overall=avg if len(valid)==len(rows) else None
    waiting=[r for r in rows if r['eligible'] and r['provisional_pct'] is not None]
    snapshot_versions=versions|{r['version'] for r in waiting}|{
        r['version'] for r in rows if r['version'] is not None}
    expected=engine.VERSION if engine else (m.VERSION if regrade else
              None if snapshot is not None else batch.get('scoring',{}).get('version'))
    mismatch=any(not v or (expected and v!=expected) for v in snapshot_versions) or len(snapshot_versions)>1
    if mismatch:
        avg=overall=None
        if display:print('评分版本不一致，已禁用批次和模块均分')
    provisional=valid+[r['provisional_pct'] for r in waiting]
    trial_mean=sum(provisional)/len(provisional) if provisional and not mismatch else None
    if waiting:overall=None
    if display:
        print('─'*48)
        print(f"客观折百  {ui.number(avg)}  ·  已计分 {len(valid)}/{len(rows)}  ·  继承 {len(batch.get('inherited',{}))} 题")
        if waiting:print('含待核试算',ui.number(trial_mean))
        if snapshot_versions:print('评分版本',ui.ids(sorted(v or '未知' for v in snapshot_versions)))
    modules={}
    if len(versions)==1 and not mismatch:
        for i in range(1,9):
            values=[r['objective_pct'] for r in rows if r['module']==i and r['objective_pct'] is not None]
            if values:modules[i]=dict(n=len(values),mean=sum(values)/len(values))
    delivered=[r['objective_pct'] for r in rows if r['eligible'] and r['objective_pct'] is not None]
    zeros=[r['id'] for r in rows if r['grading']=='execution_zero']
    success_mean=sum(delivered)/len(delivered) if delivered and not mismatch else None
    if display and zeros:print('未交付计零',ui.ids(zeros),'已交付计分均分',ui.number(success_mean))
    retry=[r['id'] for r in rows if r['retryable']]
    review=[r['id'] for r in rows if r['execution']!='not_started' and not r['retryable'] and r['grading']!='execution_zero'
            and (not r['eligible'] or r['grading']!='draft' or r['pending'])]
    if display and retry:print('可重试',ui.ids(retry))
    if display and review:print('待核查',ui.ids(review))
    audit={key:[r['id'] for r in rows if r['audit'][key]] for key in TAGS}
    if display:
        for key,title in TAGS.items():
            if audit[key]:print(title,len(audit[key]),'题',ui.ids(audit[key]))
    if save:
        summary=dest/('reviewed_summary.json' if snapshot is not None else 'summary.json')
        atomic_summary(summary,dict(agent=batch['agent'],batch=home.name,execution_version=batch.get('version'),
            scoring_version=None if mismatch else expected or next(iter(snapshot_versions),None),
            version_conflict=mismatch,audit=audit,audit_counts={k:len(v) for k,v in audit.items()},
            execution_zeros=zeros,delivered_mean=success_mean,delivered_scored=len(delivered),evaluated=len(valid),planned=len(rows),mean=avg,all_tasks=overall,modules=modules,
            provisional_mean=trial_mean,provisional_count=len(provisional),process_review=[r['id'] for r in waiting],
            execution_counts=Counter(r['execution'] for r in rows),grading_counts=Counter(r['grading'] for r in rows),
            mode=batch.get('mode','standard'),source_batch=batch.get('source_batch'),
            inherited=list(batch.get('inherited',{})),timely_timeouts=[r['id'] for r in rows if r['eligible'] and r['execution']=='timeout'],
            accepted_failures=[r['id'] for r in rows if r['eligible'] and r['execution']=='failed'],
            seconds=sum(r['seconds'] or 0 for r in rows if not r['inherited']),
            inherited_seconds=sum(r['seconds'] or 0 for r in rows if r['inherited']),
            retry=retry,review=review,rows=rows))
        if display:print('汇总',summary.relative_to(home))
    return rows
