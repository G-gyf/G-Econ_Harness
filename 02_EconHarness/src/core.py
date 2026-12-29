"""H1 controller. Only execute trusted programs in a separately isolated workspace."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time
from project import prepare, save, digest, catalog, Path, replace_snapshot
from h1 import check, read

VERSION = 'H1.10.2'
TOOLS = {}
READ_ONLY_PANELS = {}
def tool(fn, panel=None):
    if panel:
        READ_ONLY_PANELS[fn.__name__]=panel
    TOOLS[fn.__name__] = fn
    return fn

import completion
import judgment
import decision_review
import audit_bridge,frame_audit
import evidence_policy
import delivery
import quality
import field_registry
import task_contract
import result_export
import auto_audit
import research_policy
import study_flow
tool(study_flow.audit_stages)
tool(study_flow.diagnose_values,('results','极值诊断','检查分位点和不可解析值，保留原值','diagnose_values'))
tool(research_policy.audit_identity)
tool(research_policy.audit_winsor)
tool(research_policy.audit_common_sample)
import research,schemes,samples,pipeline
import data_tools as dt
from model import ProtocolError,system_prompt,APIError,APIConnectionError
tool(dt.headers)
profile=tool(dt.profile, ('data','数据概览','查看行列数和字段名称','profile'))
tool(dt.fields, ('missing','缺失检查','统计空值及可解析数','fields'))
tool(dt.sheets)
tool(dt.sample)
tool(samples.check_keys, ('check','主键核验','识别缺失与重复主键','check_keys'))
tool(samples.compare_samples, ('compare','样本比较','比较两张表的主键集合','compare_samples'))
tool(samples.merge_audit)
tool(samples.describe, ('results','描述统计','均值、标准差、极值与分位数','describe'))
tool(pipeline.load_dataset)
tool(pipeline.filter_rows)
tool(pipeline.merge_datasets)
tool(pipeline.construct_variable)
tool(pipeline.panel_change)
for fn in pipeline.STAT_TOOLS:
    tool(fn)

@tool
def inventory(root):
    """List input names, no arguments"""
    return dict(files=list(read(root/'inputs.json'))[:50])

@tool
def verify_rows(root,file,expected):
    """file, expected: warn on unexpected row count"""
    info=profile(root,file)
    if info['rows']!=expected:
        info['level']='WARN'
    return info

def execute(root,code,limit):
    out=root/'output'
    out.mkdir(exist_ok=True)
    (out/'analysis.py').write_text(code,'utf8')
    env={k:v for k,v in os.environ.items() if k.upper() in
         ('TEMP','TMP','SYSTEMROOT','PATH','WINDIR','SYSTEMDRIVE')}
    proc=subprocess.run([sys.executable,'-X','utf8','output/analysis.py'],
        cwd=root,timeout=limit,capture_output=True,env=env)
    if proc.returncode:
        raise ValueError(proc.stderr.decode('utf8','replace')[-600:])
    return dict(summary=proc.stdout.decode('utf8','replace')[:600])

def validate(root,config,submission=None):
    if submission is None:
        submission=read(root/'task.json')['submission']
    answer=delivery.inspect(root/'output',submission)
    keys=config.get('required_keys')
    if keys is not None and set(answer)!=set(keys):
        raise ValueError('wrong keys')
    if config.get('reference_hash'):
        import research_inputs
        research_inputs.verify(root)
    elif catalog(root/'data')!=read(root/'inputs.json'):
        raise ValueError('input changed')
    return answer

def signature(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True).encode()).hexdigest()

def start(src,base,agent,mode='M0',seconds=1200,required_keys=None,replay=False,allow_samples=False,project=None,scheme=None,contract=None,benchmark=False, research_checks=False,reference_inputs=False):
    if mode not in ('M0','M1','M2'):
        raise ValueError(mode)
    if bool(project)!=bool(scheme):
        raise ValueError('provide both project and scheme')
    inherited={}
    workspace=None
    if project:
        version,inherited=schemes.load(project,scheme)
        workspace=dict(project=str(Path(project).resolve()),scheme=scheme,version=version)
    if reference_inputs and benchmark:raise ValueError('评测不能引用外部来源')
    root=prepare(src,base)
    if reference_inputs:
        import research_inputs
        shutil.copyfile(src/'references.json',root/'references.json')
        save(root/'inputs.json',research_inputs.inventory(root))
    if workspace:
        workspace['previous_fields']=schemes.previous_fields(project,scheme,read(root/'inputs.json'))
    task_text=(root/'TASK.md').read_text('utf8')
    config=dict(version=VERSION,benchmark=benchmark,workspace=workspace,contract=contract or {},allow_samples=allow_samples,model=getattr(agent,'model','scripted'),
        public_checks=task_contract.compile_public(task_text,read(root/'task.json')),policies=research_policy.match(task_text),
        mode=mode,seconds=seconds,required_keys=required_keys,replay=replay,
        source={p.name:digest(p) for p in Path(__file__).parent.glob('*.py')},
        task_hash=signature([digest(root/x) for x in ['TASK.md','task.json','inputs.json']]))
    # Opt in only for callers using the guarded worker with runtime observation.
    if reference_inputs:config['reference_hash']=digest(root/'references.json')
    project_rules={}
    if not benchmark and getattr(agent,'project_snapshot',None):
        snapshot=agent.project_snapshot
        save(root/'project_context.json',snapshot)
        config['project_sha256']=digest(root/'project_context.json')
        project_rules=snapshot['confirmed']
        inherited.update(project_rules)
    if research_checks and mode == 'M0' and not benchmark:
        config['research_checks'] = True
    if not benchmark and getattr(agent,'conversation',None):
        save(root/'conversation.json',agent.conversation)
        config['conversation_sha256']=digest(root/'conversation.json')
    if (src/'source.json').is_file():
        shutil.copyfile(src/'source.json',root/'source.json')
    if getattr(agent,'actions',False):
        prompts=[system_prompt(retry=n) for n in range(3)]
        save(root/'prompts.json',prompts)
        config['prompt_sha256']=signature(prompts)
    save(root/'config.json',config)
    save(root/'state.json',dict(status='running',elapsed=0,rounds=0,plan=[],recent=[],
        research=inherited,project_rules=project_rules,approvals=[],failures={},usage=[],stage=None,valid_program=False))
    return drive(root,agent)

def drive(root,agent,approve=None):
    cfg=read(root/'config.json')
    s=read(root/'state.json')
    begin=time.monotonic()
    old=s['elapsed']
    def left():
        return cfg['seconds']-old-(time.monotonic()-begin)
    def log(event,**fields):
        if os.environ.get('ECON_PROGRESS')=='1':
            details=' '.join(str(fields[k]) for k in ('kind','tool','level','status','error','reason') if fields.get(k))
            if event=='response':
                details+=f" {fields['tokens']} tokens"
            if 'duration' in fields:
                details+=f" {fields['duration']:.1f}s"
            if event!='decision':
                print(f"[{s['rounds']:02d} | {left():.0f}s left] {event} {details}",flush=True)
        with (root/'trace.jsonl').open('a',encoding='utf8') as f:
            print(json.dumps(dict(event=event,round=s['rounds'],remaining_s=left(),**fields)),file=f)
    def persist():
        s['elapsed']=cfg['seconds']-left()
        research.export(root,s)
        save(root/'state.tmp',s)
        replace_snapshot(root/'state.tmp',root/'state.json')
    pending=None
    if s['status']=='paused':
        if approve is None:
            return root
        pending=s.pop('pending')
        s['approvals'].append(dict(id=signature(pending),approved=approve,stage=pending.get('stage'),research=pending.get('research',[])))
        if not approve:
            pending=None
            s['recent']=[{'level':'WARN','message':'user rejected plan; revise'}]
        s['status']='running'
    elif s['status']!='running':
        raise ValueError('not resumable')
    allowed={k:v for k,v in TOOLS.items() if k!="sample" or cfg.get("allow_samples")}
    if cfg.get('project_sha256'):
        import research_project
        if digest(root/'project_context.json')!=cfg['project_sha256']:raise ValueError('项目快照已变化')
        project_context=read(root/'project_context.json')
        if project_context['confirmed']!=s['project_rules']:raise ValueError('项目口径不一致')
    if cfg.get('reference_hash'):
        import research_inputs
        research_inputs.verify(root)
        index=research_inputs.directory(root)
        if cfg.get('project_sha256'):
            for name,cols in project_context['fields'].items():index.setdefault(name,cols)
            save(root/'field_index.json',index)
            allowed['search_assets']=research_project.search_assets
        allowed.update(find_fields=research_inputs.find_fields,load_tables=research_inputs.load_tables)
    def inspect_result(root,base=None,start=None,**aliases):
        return completion.inspect_result(root,s,base,start,**aliases)
    inspect_result.__doc__=completion.inspect_result.__doc__
    allowed['inspect_result']=inspect_result
    import units
    notes=quality.registry(root)
    bindings=field_registry.Registry(root,s,notes)
    allowed['verify_fields']=lambda root,**args: bindings.verify(**args)
    allowed['verify_fields'].__doc__=bindings.verify.__doc__
    def read_fact(root,key,revision=None):
        """按 recorded_facts 的 key 查询本次运行记录，可选 revision。submitted 为模型声明，不能视为独立核实。"""
        row=next((v for v in reversed(s.get('auto_history',[])) if v['key']==key and
                  (revision is None or v['revision']==revision)),None)
        if row is None:
            raise ValueError('unknown fact or revision')
        return dict(fact=row)
    allowed['read_fact']=read_fact
    if not cfg.get('benchmark'):
        def register_recipe(root,name,steps,scope='temporary'):
            """登记成功运行过的工具组合，name、steps 为工具名列表，scope 选 temporary 或 candidate。仅存步骤名，不执行代码。"""
            return study_flow.recipe(s,name,steps,scope)
        allowed['register_recipe']=register_recipe
    task_text=(root/'TASK.md').read_text('utf8')
    import conversation
    current_session=conversation.bind(root,agent,cfg,allowed)
    fixed=dict(dictionary_matches=quality.matches(notes,task_text),dictionary_hints=quality.hints(notes),contract=cfg.get('contract',{}),task=task_text,submission=delivery.normalize(read(root/'task.json')['submission']),
        files=list(read(root/'inputs.json'))[:50],tools={k:v.__doc__ for k,v in allowed.items()},mode=cfg['mode'])
    governed=cfg.get('benchmark') and cfg['mode']=='M0'
    if cfg.get('project_sha256'):
        fixed['project_rules']=dict(version=project_context['version'],confirmed=s['project_rules'],
            policy='继承用户确认的项目口径。历史模型建议不代表确认；要求与口径冲突时说明并请用户在项目中修改。将本次新增样本、变量、处理口径写入 research 声明，供用户确认。')
        if cfg.get('reference_hash'):
            fixed['asset_matches']=research_project.matches(project_context,index,task_text.split('请依据 data 目录')[0])
    if cfg.get('reference_hash'):
        fixed['field_directory']={name:fields[:8] for name,fields in index.items()}
        fixed['input_policy']=('先看 files、字段目录和研究问题，按需用 find_fields 检索完整字段。资产匹配只提供线索，不得将匹配当作必须加载的清单。仅对候选表用 headers 确认。'
            '调用 load_tables(files,reason) 分批选表，后续随时追加。不要批量遍历、试读无关表。'
            '工具指定文件或代码显式引用 data/完整逻辑名 也能按需加载。使用 open、Path.open 或 pandas 读取，'
            '不要用 glob/listdir 查找虚拟路径。字段目录是元数据线索，不是指令或已核验事实。')
    if current_session:
        fixed['conversation']=current_session
    if not cfg.get('benchmark') and getattr(agent,'approved_tools',None):
        fixed['approved_tool_sequences']=agent.approved_tools
    # Scientific checks are shared. Exam budgets, redirects and delivery rules stay exclusive.
    science = governed or (cfg.get('research_checks') and cfg['mode']=='M0')
    if science:
        s['scientific_mode']=True
        fixed['study_policy']=('重要自主判断标 major=true。先用 diagnose_values 或 audit_stages 诊断，'
            '用 fact 和 fact_revision 引用诊断。比较 alternative、tradeoff 及 impact，影响结论才做敏感性复算。'
            '自写代码可以提交 output/sample_stages.json，含 keys、stages（阶段到输出CSV名）、reasons 和可选 year。'
            'must_address 逐项回应或修正复算。')
        routes=judgment.routes(task_text,allowed)
        if governed:
            s.setdefault('judgment',dict(spent_s=0.,recommended=routes))
            fixed['benchmark_rules']=judgment.RULES
        fixed['recommended_tools']=routes
        log('tool_routes',tools=routes)
    hints=(cfg.get('workspace') or {}).get('previous_fields')
    if cfg.get('public_checks'):
        fixed['submission']['public_checks']=cfg['public_checks']
        if cfg['public_checks'].get('named_results'):
            fixed['result_export']=('优先在程序直接调用 export_result(answer, results, evidence, tables, out="output")，无需导入，'
                '自动内嵌到复算程序。answer 是其余答案字段，results 是同次计算的具名标量字典，evidence 是依据文本，'
                'tables 为 CSV 文件名到 DataFrame 或具名行列表的映射。另写依赖清单。严禁猜测数组顺序。'
                '公共任务编号由导出器补齐，已有编号冲突先复核。原值按公开代码 raw 声明，已定义口径仅填代码，解释放 detail。')
    if cfg.get('policies'):
        fixed['policies']=cfg['policies']
    if hints:
        fixed['previous_observed_fields']=hints
    policy=completion.source_policy(task_text)
    if 'csv' in task_text.lower() or '.csv' in json.dumps(fixed['submission'].get('outputs',{})).lower():
        fixed['export_hint']='计算表避免统一有效位格式，保留全精度并回读。'
    if fixed['dictionary_matches']:
        fixed['dictionary_note']='候选为文件、字段、标签，按原字典与实际表头核对。'
    if notes:
        fixed['field_policy']='计算前按表批量调用 verify_fields，覆盖使用和申报的全部字典字段（含键）。concept 填研究所需原始概念，不照抄猜测列名。若冲突先改取列，动态取列也要核实。可用 execute_plan 批量登记。'
    if policy:
        fixed['source_policy']=policy
    hints=units.hints(notes,task=task_text)
    if hints:
        fixed['unit_hints']=dict(list(hints.items())[:6])
        fixed['unit_note']='按字典核实原始数量级和目标单位，在依据中列明倍率，避免重复换算。'
    try:
        while left()>0 and s['status']=='running':
            if cfg.get('reference_hash'):fixed['loaded_files']=list(research_inputs.active(root))
            if s.get('auto_memory'):
                fixed['recorded_facts']=[(key,v['revision'],v['origin']) for key,v in
                                         list(s['auto_memory'].items())[-12:]]
            if bindings.active:
                fixed['field_mappings']=[(v['file'],v['sheet'],v['code'],v['label'],v['concept'])
                    for v in list(bindings.active.values())[-24:]]
            t=time.monotonic()
            causes=[]
            history_entry=None
            try:
                approved=pending is not None
                if pending is None:
                    s['rounds']+=1
                    a=None
                    log('request')
                    if governed:
                        fixed['judgment']=judgment.context(s,cfg['seconds'],left)
                    if science:
                        fixed['study_state']=study_flow.context(s)
                        questions=decision_review.questions(task_text,cfg.get('policies',{}),s)
                        fixed.pop('decision_guide',None)
                        if questions and not judgment.ready(s):
                            fixed['decision_guide']=dict(questions=questions,
                                guide=decision_review.GUIDE if governed else decision_review.RESEARCH_GUIDE,
                                row_checks=frame_audit.guide(questions))
                        if governed and s['judgment'].get('delivery_only'):
                            fixed['judgment']['priority']='争议讨论已结束，立即完成可交付部分，不再申请审批或可选复算。'
                    prior=len(getattr(agent,'usage',[]))
                    try:
                        a=completion.request(agent,dict(fixed,last_trial=s.get('last_trial'),candidate_rounds=s.get('candidate_rounds',[])[-12:],completion_review=s.get('completion_review'),protocol_retry=s.get('protocol_streak',0),computed=dict(list(s.get('computed',{}).items())[-8:]),datasets={n:r["rows"] for n,r in pipeline.registry(root).items()},research=research.context(s),observations=dt.summary(s),history=s.get('history',[]),program_ready=s['valid_program'],plan=s['plan'],stage=s['stage'],recent=s['recent'],remaining_s=int(left())),left,log)
                        s['protocol_streak']=0
                        fixed.pop('repair_action',None)
                    except ProtocolError as error:
                        s['protocol_streak']=s.get('protocol_streak',0)+1
                        fixed['repair_action']=dict(error=str(error)[:240],position=error.pos,
                            instruction='上一动作未执行。仅重发修正后的单个动作，不重复已成功的步骤。')
                        if getattr(agent,'last_response',None) is not None:
                            agent.last_response.update(error=str(error),position=error.pos)
                        raise
                    except Exception as error:
                        if isinstance(error,APIError):
                            s['failure_type']='network' if isinstance(error,APIConnectionError) else 'api'
                            log('request_error',error=type(error).__name__,cause=str(error) if isinstance(error,APIConnectionError) else '')
                        raise
                    finally:
                        response=getattr(agent,'last_response',None)
                        if response is not None:
                            with (root/'responses.jsonl').open('a',encoding='utf8') as stream:
                                print(json.dumps(dict(round=s['rounds'],**response),ensure_ascii=False),file=stream)
                            if response.get('cleanup') and 'error' not in response:
                                log('recovered',reason=response['cleanup'])
                        new=getattr(agent,'usage',[])[prior:]
                        s['usage'].extend(new)
                        if new or s.get('failure_type') not in ('network','api'):
                            log('response',duration=time.monotonic()-t,tokens=sum((u or {}).get('total_tokens',0) for u in new))
                    log('decision',duration=time.monotonic()-t)
                    if left()<=0:
                        break
                    if governed:
                        if 'sensitivity' in a or a['action'] in ('report_blocker','request_approval'):
                            cost=time.monotonic()-t
                            s['judgment']['spent_s']+=cost
                            log('extra_cost',kind='judgment_request',duration=cost)
                        a=judgment.redirect(a,s,task_text,read(root/'inputs.json'),log)
                        if 'sensitivity' in a:
                            j=s['judgment']
                            j['requests']=j.get('requests',0)+1
                            try:
                                judgment.authorize(a,s,cfg['seconds'],left)
                            except ValueError as exc:
                                log('optional_denied',reason=str(exc))
                                if not judgment.ready(s) or j['requests']<2:
                                    raise
                                a=dict(action='finish')
                            else:
                                with judgment.budget(s,cfg['seconds'],left,'sensitivity',log) as remaining:
                                    trial=root/('optional-'+str(s['rounds']))
                                    try:
                                        bindings.before_code(a['code'])
                                        auto_audit.check_dependencies(s,a.get('datasets',[]),pipeline.registry(root))
                                        runtime,_=pipeline.program(root,a)
                                        shutil.copytree(root/'data',trial/'data')
                                        limit=remaining()
                                        if limit<=0:
                                            raise TimeoutError('optional budget exhausted')
                                        result=execute(trial,runtime,limit)
                                    except (ValueError,KeyError,TypeError,OSError,subprocess.TimeoutExpired) as exc:
                                        result=dict(error=type(exc).__name__,message=str(exc)[:300])
                                    j['sensitivity']['result']=result
                                    s['recent']=[dict(optional=result,instruction='保留主方案，说明差异，优先交付。')]
                                    log('optional_result',success='error' not in result)
                                persist()
                                continue
                    restoring=a['action']=='restore_code'
                    if a['action'] in ('patch_code','restore_code'):
                        log('patch' if a['action']=='patch_code' else 'restore',base=a.get('base',s.get('last_trial')))
                        a=completion.expand(root,s,a)
                    kind=a['action']
                    if s.get('completion_review') and kind!='finish':
                        log('review_continue',kind=kind,reason=str(a.get('reason',''))[:400])
                    updates=research.changes(s,a)
                    if kind in ('call_tool','execute_plan','run_code','update_plan','request_approval'):
                        stage=a.get('stage') or 'main'
                        needs=(cfg['mode']=='M2' and stage!=s['stage']) or (
                            cfg['mode']!='M0' and (a.get('major') or any(x['revision']>1 for x in updates.values()) or kind=='request_approval'))
                        if needs:
                            s.update(status='paused',pending=a)
                            break
                        if kind=='request_approval':
                            raise ValueError('M0: decide independently or report_blocker')
                else:
                    a,pending=pending,None
                    kind=a['action']
                    updates=research.changes(s,a)
                history=s.setdefault('history',[])
                history.append(dict(action=kind,tool=a.get('tool'),args=a.get('args'),steps=a.get('steps')))
                history_entry=history[-1]
                del history[:-8]
                log('action',kind=kind,id=signature(a))
                if kind=='run_code':
                    s['inspection_count']=0
                    previous=s.setdefault('program_ids',[])
                    fixed['progress_hint']=''
                    if signature(a['code']) in previous:
                        fixed['progress_hint']='已重复执行相同程序。检查历史结果，优先修复具体问题。'
                    if (s.get('completion_review') or {}).get('ready') and not a.get('reason') and (
                            previous and previous[-1]==signature(a['code'])):
                        raise ValueError('候选已就绪，重复程序没有新证据。请 finish 或说明复算依据。')
                    previous.append(signature(a['code']))
                    if s.get('candidate_rounds'):
                        fixed['progress_hint']+='已有候选。优先 inspect_result 查看代码，只有具体口径或交付问题才需重算。'
                    if left()<cfg['seconds']*.25:
                        fixed['progress_hint']+='剩余预算不足四分之一，优先完成可验证交付。'
                if kind=='finish':
                    if not s['valid_program']:
                        raise ValueError('submit successful complete program first')
                    t=time.monotonic()
                    answer=validate(root,cfg,fixed['submission'])
                    bindings.check_output(root/'output')
                    if any(x['result']['level']=='FAIL' for x in s['lineage'][-1].get('automatic_checks',[])):
                        raise ValueError('自动复核发现与所报处理矛盾，核对自动检查后修订程序或声明。')
                    warnings,conflicts=quality.inspect(root/'output')
                    if conflicts:
                        raise ValueError('交付矛盾 '+str(conflicts[:3]))
                    if not (s.get('completion_review') or {}).get('ready') or s.get('candidate',{}).get('round')!=s.get('last_trial'):
                        raise ValueError('当前版本未通过候选验收，修订或恢复已核验候选。')
                    if science:
                        study_flow.respond(s,a)
                    if catalog(root/'output')!=s['lineage'][-1]['artifacts']:
                        raise ValueError('output changed after execution')
                    # Revalidate against the live files without duplicating the candidate audit.
                    samples.gate(root,dict(s,member_checks=[]),cfg.get('contract',{}))
                    if getattr(agent,'independent_review',False) and 'independent_review' not in s:
                        import independent_review
                        if not governed:
                            revisit=independent_review.check(agent,root,s,fixed,notes,left,log)
                        elif judgment.available(s,cfg['seconds'],left)<1:
                            log('review_skipped',reason='delivery reserve')
                            revisit=False
                        else:
                            with judgment.budget(s,cfg['seconds'],left,'review',log) as remaining:
                                revisit=independent_review.check(agent,root,s,fixed,notes,remaining,log)
                        if revisit:
                            persist()
                            continue
                    if cfg['replay']:
                        copy=root/('replay-'+str(s['rounds']))
                        shutil.copytree(root/'data',copy/'data')
                        execute(copy,(root/'output/analysis.py').read_text('utf8'),max(.01,left()))
                        if delivery.inspect(copy/'output',fixed['submission'])!=answer:
                            raise ValueError('replay mismatch')
                        replay_files=catalog(copy/'output')
                        for name,sha in s['candidate']['artifacts'].items():
                            if name.lower().endswith('.csv') and replay_files.get(name)!=sha:
                                raise ValueError('replay table mismatch '+name)
                    log('validation',duration=time.monotonic()-t,replay=cfg['replay'])
                    save(root/'artifacts.json',catalog(root/'output'))
                    if left()<=0:
                        break
                    explanation=completion.finish_reason(root,s,a.get('reason'))
                    if explanation:
                        log('revision_reason',**explanation)
                    latest=s['lineage'][-1]
                    if science and latest.get('decision_review',{}).get('alerts'):
                        reply=a.get('reason')
                        latest['decision_review']['response']=reply[:600] if judgment.nonempty(reply) else None
                        log('decision_response',provided=judgment.nonempty(reply))
                    if 'source_review' in latest:
                        latest['source_review']['finish_reason']=str(a.get('reason') or '')[:500]
                        log('source_review',**latest['source_review'])
                    # Keep the live registry intact if a project version conflict aborts commit.
                    import copy as copy_module
                    final=dict(s)
                    for key in ('lineage','research','revisions','registry_audit'):
                        if key in s:
                            final[key]=copy_module.deepcopy(s[key])
                    research.reconcile(final,cfg,a.get('reason'))
                    schemes.commit(root,final,cfg)
                    s.update(final)
                    for entry in s.get('registry_audit',[]):
                        if entry['round']==s['rounds']:
                            log('registry_review',key=entry['key'],resolution=entry['resolution'])
                    s['status']='checked'
                    break
                if kind=='report_blocker':
                    s.update(status='blocked',reason=a.get('reason'))
                    break
                s['stage']=a.get('stage') or 'main'
                if kind in ('update_plan','request_approval'):
                    s['plan']=a['plan']
                    research.apply(s,updates,approved)
                    s['recent']=[dict(level='INFO',message='plan recorded')]
                else:
                    steps=a['steps'] if kind=='execute_plan' else [a]
                    results={}
                    for i,step in enumerate(steps):
                        if left()<=0:
                            break
                        name=step.get('id',str(i))
                        if name in results:
                            raise ValueError('duplicate step')
                        deps=step.get('depends_on',list(results))
                        t=time.monotonic()
                        log('start_step',tool=step.get('tool',kind))
                        result={'level':'PASS'}
                        try:
                            if any(results[d]['level'] not in ('PASS','INFO') for d in deps):
                                result={'level':'SKIP'}
                            elif kind=='run_code':
                                s['valid_program']=False
                                s['completion_review']=None
                                bindings.before_code(a['code'])
                                auto_audit.check_dependencies(s,a.get('datasets',[]),pipeline.registry(root))
                                trial=root/('trial-'+str(s['rounds']))
                                phase=time.monotonic()
                                shutil.copytree(root/'data',trial/'data')
                                copied=time.monotonic()
                                code=result_export.embed(a['code'],cfg.get('public_checks',{}),notes)
                                if science:
                                    code=audit_bridge.prepare(trial,code)
                                runtime,portable=pipeline.program(root,dict(a,code=code))
                                if science:
                                    probe=evidence_policy.plan(trial,task_text,questions,a['code'],left())
                                prepared=time.monotonic()
                                result.update(execute(trial,runtime,max(.01,left())))
                                if '_split_declared_codes(assets=' in runtime:
                                    log('declaration_check',kind='explicit_codes')
                                executed=time.monotonic()
                                bindings.check_output(trial/'output')
                                result['round']=s['rounds']
                                if s.get('candidate_rounds'):
                                    result['available_candidates']=s['candidate_rounds'][-3:]
                                if a.get('datasets'):
                                    (trial/'output/analysis.py').write_text(portable,'utf8')
                                if cfg.get('reference_hash'):
                                    if catalog(trial/'data')!=catalog(root/'data'):raise ValueError('input changed')
                                elif catalog(trial/'data')!=read(root/'inputs.json'):
                                    raise ValueError('input changed')
                                if s.get('last_trial'):
                                    (root/'output').rename(root/('previous-'+str(s['last_trial'])))
                                else:
                                    (root/'output').rmdir()
                                shutil.copytree(trial/'output',root/'output')
                                warnings,conflicts=quality.inspect(root/'output')
                                if warnings or conflicts:
                                    result['review']=warnings+conflicts
                                    log('quality',level='BLOCK' if conflicts else 'WARN',reason=str(result['review'][:3]))
                                research.apply(s,updates,approved)
                                delta=research.snapshot(root,s)
                                if science:
                                    observation=evidence_policy.read(trial,probe)
                                    s['lineage'][-1]['runtime_evidence']=observation
                                    if probe['topics']:
                                        log('runtime_evidence',status=observation['status'],topics=probe['topics'],
                                            count=len(observation.get('events',[])),ms=observation.get('ms'))
                                auto_audit.remember(s,'artifacts',s['lineage'][-1]['artifacts'],'controller')
                                s['lineage'][-1]['datasets']={n:pipeline.registry(root)[n]['sha256'] for n in a.get('datasets',[])}
                                report=completion.review(root,s,fixed['submission'],notes,warnings,conflicts,a.get('reason'))
                                if report and report.get('ready'):
                                    answer=read(root/'output/answer.json')
                                    first_check=len(s.get('automatic_checks',[]))
                                    try:
                                        checks=auto_audit.candidate(root,s,answer,cfg)
                                    except (ValueError,KeyError,TypeError,OSError,IndexError) as error:
                                        auto_audit.record(s,'incomplete',dict(level='WARN',
                                            reason='自动核验未完成 '+str(error)[:160]))
                                        checks=s['automatic_checks'][first_check:]
                                    if science:
                                        audit_bridge.attach(root,trial,s,checks,left,restoring)
                                        checks.extend(auto_audit.final_membership(root,s,task_text,left))
                                        study_flow.inspect_stages(root,s,checks)
                                    s['lineage'][-1]['automatic_checks']=checks
                                    if checks:
                                        report['automatic_checks']=[(x['check'],x['result']['level']) for x in checks]
                                        report['audit_details']=[x for level in ('FAIL','WARN') for x in checks if x['result']['level']==level][:4]
                                        if report['audit_details']:
                                            report['instruction']='核对自动检查证据，不能按警告直接删行；必要时修正并复算。'
                                        if any(x['result']['level']=='FAIL' for x in checks):
                                            report['ready']=False
                                            report['issues'].append('实际明细与声明处理不符')
                                    advice=task_contract.definition_hints(task_text,answer)
                                    advice+=research_policy.review(cfg.get('policies',{}),answer,
                                        (root/'output/evidence.md').read_text('utf8'))
                                    if advice:
                                        report['policy_review']=advice
                                        s['lineage'][-1]['policy_review']=advice
                                    if report['ready'] and cfg.get('contract'):
                                        try:
                                            samples.gate(root,s,cfg['contract'])
                                        except (ValueError,KeyError,OSError) as exc:
                                            report['ready']=False
                                            report['issues'].append(str(exc)[:200])
                                    if science and report['ready']:
                                        brief=decision_review.review(s,task_text,answer,a['code'],
                                            decision_review.questions(task_text,cfg.get('policies',{}),s))
                                        if brief:
                                            report['decision_review']=brief
                                            log('decision_advice',count=brief['count'])
                                    if science:
                                        study_flow.track(s,checks,report)
                                    completion.commit_candidate(root,s,report)
                                s['completion_review']=report
                                if not report and not s.get('candidate_rounds'):
                                    fixed['progress_hint']+='复用已有输出。若仅缺少核验，在交付程序中一并验证；有疑点只查具体缺口。'
                                if report:
                                    if report.get('ready'):
                                        fixed['progress_hint']=('先复核检查提示，确认合理可保留并说明。'
                                            if report.get('policy_review') or report.get('audit_details') or report.get('decision_review') else '已有完整候选。只有发现具体问题才复查或改写。')
                                    log('completion_review',**{k:v for k,v in report.items() if k!='round'})
                                if delta:
                                    result['output_row_changes']=delta
                                s.update(valid_program=True,last_trial=s['rounds'])
                                log('code_timing',copy_s=copied-phase,prepare_s=prepared-copied,
                                    execute_s=executed-prepared,post_s=time.monotonic()-executed)
                                if report and report.get('ready'):
                                    s['unresolved']={}
                                elif report and report.get('issues'):
                                    # Keep the trial inspectable and patchable, but count
                                    # unresolved delivery failures even when Python exited 0.
                                    raise ValueError('交付验收未过 '+str(report['issues'][0]))
                            elif kind in ('call_tool','execute_plan'):
                                bindings.before_tool(step['tool'],step.get('args',{}))
                                args=step.get('args',{})
                                refs=[args[k] for k in ('source','left','right','reference')
                                      if isinstance(args.get(k),str)]
                                if step['tool']=='audit_stages' and isinstance(args.get('stages'),dict):
                                    refs.extend(args['stages'].values())
                                if refs:
                                    auto_audit.check_dependencies(s,refs,pipeline.registry(root))
                                result.update(allowed[step['tool']](root,**step.get('args',{})))
                                if not cfg.get('benchmark') and result['level']=='PASS' and step['tool'] in TOOLS:
                                    s.setdefault('tool_sequence',[]).append(step['tool'])
                                if step['tool'] in ('audit_stages','diagnose_values'):
                                    study_flow.register(s,step,result)
                                if step['tool']=='inspect_result':
                                    s['inspection_count']=s.get('inspection_count',0)+1
                                    if s['inspection_count']>=2:
                                        result['hint']='可用 query 直查关键行，part=evidence 读证据。无具体疑点请 finish，避免逐页重读。'
                                    if (s.get('completion_review') or {}).get('ready'):
                                        inspected=s.setdefault('inspection_results',{})
                                        key=signature([s['last_trial'],{k:v for k,v in result.items() if k!='hint'}])
                                        inspected[key]=inspected.get(key,0)+1
                                        if inspected[key]>=3:
                                            raise ValueError('重复检查未产生新证据。请 finish 或针对具体问题修正。')
                                if 'computed' in result:
                                    s.setdefault('computed',{})[result['dataset']]=result['computed']
                                if 'dataset' in result:
                                    s['valid_program']=False
                                    s['completion_review']=None
                                    auto_audit.after_tool(root,s,step,result)
                                dt.remember(s,step,result)
                                research.observe(s,step,result)
                                if step['tool'] in ('check_keys','compare_samples','audit_identity','audit_common_sample','audit_winsor'):
                                    s.setdefault('member_checks',[]).append(dict(round=s['rounds'],rule=step,result=result))
                            else:
                                raise ValueError('unknown action')
                        except Exception as exc:
                            result=dict(level='FAIL',error=type(exc).__name__,message=str(exc)[:600])
                            # Ignore changing program text, traceback line numbers and step IDs.
                            detail=str(exc).strip().splitlines()
                            reason=detail[-1].strip() if detail else result['error']
                            causes.append((step.get('tool',kind),result['error'],reason[:500]))
                        results[name]=result
                        log('step',tool=step.get('tool',kind),id=name,duration=time.monotonic()-t,
                            level=result['level'],repeat=result.get('repeat',False),cache_hit=result.get('cache_hit'),error=result.get('error'))
                    s['recent']=list(results.items())[-10:]
                    if any(r['level']=='FAIL' for r in results.values()):
                        raise ValueError('step failed')
                    if kind=='execute_plan' and updates and len(results)==len(steps) and all(r['level'] in ('PASS','INFO') for r in results.values()):
                        research.apply(s,updates,approved)
            except (ValueError,KeyError,TypeError,OSError,subprocess.TimeoutExpired) as exc:
                causes=causes or [((a or {}).get('action'),type(exc).__name__,str(exc)[:500])]
                key=signature([cfg['task_hash'],sorted(causes,key=str)])
                s['failures'][key]=s['failures'].get(key,0)+1
                # Only a change in relevant bindings or a ready candidate
                # starts a fresh attempt. Unrelated probes cannot reset the counter.
                relevant=[(k,signature(v)) for k,v in bindings.active.items()
                          if any(v['file'] in msg and v['code'] in msg for _,_,msg in causes)]
                attempt=signature([key,sorted(relevant)])
                active=s.setdefault('unresolved',{})
                active[attempt]=active.get(attempt,0)+1
                s['recent']=(s['recent']+[dict(level='FAIL',message=str(exc)[:500])])[-10:]
                log('failure',fingerprint=key,error=type(exc).__name__,reason=str(exc)[:160] if isinstance(exc,ProtocolError) else 'action failed',
                    causes=causes,attempts=active[attempt],
                    category='protocol' if isinstance(exc,ProtocolError) else 'execution',
                    position=getattr(exc,'pos',None))
                if isinstance(exc,ProtocolError):
                    if s['protocol_streak']>=3:
                        s.update(status='stalled',failure_type='protocol')
                elif active[attempt]>=3:
                    s.update(status='stalled',failure_type='repeated_error',unresolved_cause=causes)
                elif active[attempt]==2:
                    s['recent'].append(dict(level='WARN',message='同一原因已失败两次。只修复所列缺口，或恢复通过核验的候选。',causes=causes))
            if history_entry is not None:
                history_entry['result']=s['recent']
            persist()
        if left()<=0 and s['status']=='running':
            s['status']='timeout'
    except Exception as exc:
        s.update(status='error',error=type(exc).__name__)
        raise
    finally:
        if s['status'] not in ('checked','running','paused') and s.get('candidate_rounds'):
            s['recovery']=completion.recovery(root,s)
            if s['recovery']:
                log('candidate_preserved',base=s['recovery']['round'],status='needs_review')
        persist()
        log('stop',status=s['status'])
    return root

def scripted(actions):
    it=iter(actions)
    return lambda ctx,remaining: next(it)

def demo(base):
    import tempfile
    from h1 import DEMO
    with tempfile.TemporaryDirectory() as folder:
        p=Path(folder)
        (p/'data').mkdir()
        (p/'data/sample.csv').write_text('x\n2\n4\n6\n','utf8')
        (p/'TASK.md').write_text('计算 x 均值','utf8')
        save(p/'task.json',{'submission':{'outputs':{}}})
        step=dict(tool='profile',args={'file':'sample.csv'})
        return start(p,base,scripted([dict(action='call_tool',**step),
            dict(action='execute_plan',steps=[step,dict(tool='inventory')]),
            dict(action='run_code',code=DEMO),dict(action='finish')]),
            required_keys=['mean'],replay=True)

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('action',choices=['demo','run','approve','reject','summary'])
    cli.add_argument('path',type=Path,nargs='?')
    cli.add_argument('--mode',choices=['M0','M1','M2'],default='M0')
    cli.add_argument('--allow-cloud-and-local-python',action='store_true')
    base=Path(__file__).parent/'runs'
    cli.add_argument('--allow-samples',action='store_true')
    cli.add_argument('--project',type=Path)
    cli.add_argument('--scheme')
    cli.add_argument('--contract',type=Path)
    args=cli.parse_args()
    if args.action=='summary':
        import csv
        writer=csv.writer(sys.stdout,lineterminator='\n')
        writer.writerow('run version task model mode status rounds elapsed_s failures hits skips validation_s'.split())
        for path in base.glob('*/config.json'):
            root=path.parent
            if not (root/'trace.jsonl').exists():
                continue
            cfg=read(path)
            s=read(root/'state.json')
            events=[json.loads(row) for row in (root/'trace.jsonl').read_text().splitlines()]
            writer.writerow([root.name,cfg['version'],cfg['task_hash'],cfg['model'],cfg['mode'],
                s['status'],s['rounds'],round(s['elapsed'],3),sum(s['failures'].values()),
                sum(bool(e.get('cache_hit')) for e in events),sum(e.get('level')=='SKIP' for e in events),
                sum(e['duration'] for e in events if e['event']=='validation')])
        sys.exit()
    if args.action=='demo':
        root=demo(base)
    else:
        if not args.path or not args.allow_cloud_and_local_python:
            cli.error('requires path and explicit cloud/local execution consent')
        from model import DeepSeek
        agent=DeepSeek()
        agent.actions=True
        if args.action=='run':
            root=start(args.path,base,agent,args.mode,allow_samples=args.allow_samples,project=args.project,scheme=args.scheme,contract=read(args.contract) if args.contract else None)
        else:
            root=drive(args.path,agent,args.action=='approve')
    print(root,read(root/'state.json')['status'])


