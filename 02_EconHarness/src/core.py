"""H1 controller. Only execute trusted programs in a separately isolated workspace."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time
from project import prepare, save, digest, catalog, Path
from h1 import check, read

TOOLS = {}
def tool(fn):
    TOOLS[fn.__name__] = fn
    return fn

import completion
import delivery
import quality
import research,schemes,samples,pipeline
import data_tools as dt
from model import ProtocolError,system_prompt,APIError,APIConnectionError
tool(dt.headers)
profile=tool(dt.profile)
tool(dt.fields)
tool(dt.sheets)
tool(dt.sample)
tool(samples.check_keys)
tool(samples.compare_samples)
tool(samples.merge_audit)
tool(samples.describe)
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
    if catalog(root/'data')!=read(root/'inputs.json'):
        raise ValueError('input changed')
    return answer

def signature(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True).encode()).hexdigest()

def start(src,base,agent,mode='M0',seconds=1200,required_keys=None,replay=False,allow_samples=False,project=None,scheme=None,contract=None):
    if mode not in ('M0','M1','M2'):
        raise ValueError(mode)
    if bool(project)!=bool(scheme):
        raise ValueError('provide both project and scheme')
    inherited={}
    workspace=None
    if project:
        version,inherited=schemes.load(project,scheme)
        workspace=dict(project=str(Path(project).resolve()),scheme=scheme,version=version)
    root=prepare(src,base)
    if workspace:
        workspace['previous_fields']=schemes.previous_fields(project,scheme,read(root/'inputs.json'))
    config=dict(version='H1.7.2.1',workspace=workspace,contract=contract or {},allow_samples=allow_samples,model=getattr(agent,'model','scripted'),
        mode=mode,seconds=seconds,required_keys=required_keys,replay=replay,
        source={p.name:digest(p) for p in Path(__file__).parent.glob('*.py')},
        task_hash=signature([digest(root/x) for x in ['TASK.md','task.json','inputs.json']]))
    if (src/'source.json').is_file():
        shutil.copyfile(src/'source.json',root/'source.json')
    if getattr(agent,'actions',False):
        prompts=[system_prompt(retry=n) for n in range(3)]
        save(root/'prompts.json',prompts)
        config['prompt_sha256']=signature(prompts)
    save(root/'config.json',config)
    save(root/'state.json',dict(status='running',elapsed=0,rounds=0,plan=[],recent=[],
        research=inherited,approvals=[],failures={},usage=[],stage=None,valid_program=False))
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
        (root/'state.tmp').replace(root/'state.json')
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
    def inspect_result(root,base=None,start=None,**aliases):
        return completion.inspect_result(root,s,base,start,**aliases)
    inspect_result.__doc__=completion.inspect_result.__doc__
    allowed['inspect_result']=inspect_result
    import units
    notes=quality.registry(root)
    task_text=(root/'TASK.md').read_text('utf8')
    fixed=dict(dictionary_matches=quality.matches(notes,task_text),dictionary_hints=quality.hints(notes),contract=cfg.get('contract',{}),task=task_text,submission=delivery.normalize(read(root/'task.json')['submission']),
        files=list(read(root/'inputs.json'))[:50],tools={k:v.__doc__ for k,v in allowed.items()},mode=cfg['mode'])
    hints=(cfg.get('workspace') or {}).get('previous_fields')
    if hints:
        fixed['previous_observed_fields']=hints
    policy=completion.source_policy(task_text)
    if 'csv' in task_text.lower() or '.csv' in json.dumps(fixed['submission'].get('outputs',{})).lower():
        fixed['export_hint']='计算表避免统一有效位格式，保留全精度并回读。'
    if fixed['dictionary_matches']:
        fixed['dictionary_note']='候选为文件、字段、标签，按原字典与实际表头核对。'
    if policy:
        fixed['source_policy']=policy
    hints=units.hints(notes,task=task_text)
    if hints:
        fixed['unit_hints']=dict(list(hints.items())[:6])
        fixed['unit_note']='按字典核实原始数量级和目标单位，在依据中列明倍率，避免重复换算。'
    try:
        while left()>0 and s['status']=='running':
            t=time.monotonic()
            try:
                approved=pending is not None
                if pending is None:
                    s['rounds']+=1
                    a=None
                    log('request')
                    prior=len(getattr(agent,'usage',[]))
                    try:
                        a=completion.request(agent,dict(fixed,last_trial=s.get('last_trial'),candidate_rounds=s.get('candidate_rounds',[])[-12:],completion_review=s.get('completion_review'),protocol_retry=s.get('protocol_streak',0),computed=dict(list(s.get('computed',{}).items())[-8:]),datasets={n:r["rows"] for n,r in pipeline.registry(root).items()},research=research.context(s),observations=dt.summary(s),history=s.get('history',[]),program_ready=s['valid_program'],plan=s['plan'],stage=s['stage'],recent=s['recent'],remaining_s=int(left())),left,log)
                        s['protocol_streak']=0
                    except ProtocolError as error:
                        s['protocol_streak']=s.get('protocol_streak',0)+1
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
                del history[:-8]
                log('action',kind=kind,id=signature(a))
                if kind=='run_code':
                    s['inspection_count']=0
                    previous=s.setdefault('program_ids',[])
                    fixed['progress_hint']=''
                    if signature(a['code']) in previous:
                        fixed['progress_hint']='已重复执行相同程序。检查历史结果，优先修复具体问题。'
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
                    warnings,conflicts=quality.inspect(root/'output')
                    if conflicts:
                        raise ValueError('交付矛盾 '+str(conflicts[:3]))
                    if catalog(root/'output')!=s['lineage'][-1]['artifacts']:
                        raise ValueError('output changed after execution')
                    samples.gate(root,s,cfg.get('contract',{}))
                    if getattr(agent,'independent_review',False) and 'independent_review' not in s:
                        import independent_review
                        if independent_review.check(agent,root,s,fixed,notes,left,log):
                            persist()
                            continue
                    if cfg['replay']:
                        copy=root/('replay-'+str(s['rounds']))
                        shutil.copytree(root/'data',copy/'data')
                        execute(copy,(root/'output/analysis.py').read_text('utf8'),max(.01,left()))
                        if delivery.inspect(copy/'output',fixed['submission'])!=answer:
                            raise ValueError('replay mismatch')
                    log('validation',duration=time.monotonic()-t,replay=cfg['replay'])
                    save(root/'artifacts.json',catalog(root/'output'))
                    if left()<=0:
                        break
                    explanation=completion.finish_reason(root,s,a.get('reason'))
                    if explanation:
                        log('revision_reason',**explanation)
                    latest=s['lineage'][-1]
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
                                trial=root/('trial-'+str(s['rounds']))
                                phase=time.monotonic()
                                shutil.copytree(root/'data',trial/'data')
                                copied=time.monotonic()
                                runtime,portable=pipeline.program(root,a)
                                prepared=time.monotonic()
                                result.update(execute(trial,runtime,max(.01,left())))
                                executed=time.monotonic()
                                result['round']=s['rounds']
                                if s.get('candidate_rounds'):
                                    result['available_candidates']=s['candidate_rounds'][-3:]
                                if a.get('datasets'):
                                    (trial/'output/analysis.py').write_text(portable,'utf8')
                                if catalog(trial/'data')!=read(root/'inputs.json'):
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
                                report=completion.review(root,s,fixed['submission'],notes,warnings,conflicts,a.get('reason'))
                                s['completion_review']=report
                                if not report and not s.get('candidate_rounds'):
                                    fixed['progress_hint']+='复用已有输出。若仅缺少核验，在交付程序中一并验证；有疑点只查具体缺口。'
                                if report:
                                    if report.get('ready'):
                                        fixed['progress_hint']='已有完整候选。只有发现具体问题才复查或改写。'
                                    log('completion_review',**{k:v for k,v in report.items() if k!='round'})
                                s['lineage'][-1]['datasets']={n:pipeline.registry(root)[n]['sha256'] for n in a.get('datasets',[])}
                                if delta:
                                    result['output_row_changes']=delta
                                s.update(valid_program=True,last_trial=s['rounds'])
                                log('code_timing',copy_s=copied-phase,prepare_s=prepared-copied,
                                    execute_s=executed-prepared,post_s=time.monotonic()-executed)
                            elif kind in ('call_tool','execute_plan'):
                                result.update(allowed[step['tool']](root,**step.get('args',{})))
                                if step['tool']=='inspect_result':
                                    s['inspection_count']=s.get('inspection_count',0)+1
                                    if s['inspection_count']>=2:
                                        result['hint']='可用 query 直查关键行，part=evidence 读证据。无具体疑点请 finish，避免逐页重读。'
                                if 'computed' in result:
                                    s.setdefault('computed',{})[result['dataset']]=result['computed']
                                if 'dataset' in result:
                                    s['valid_program']=False
                                    s['completion_review']=None
                                dt.remember(s,step,result)
                                research.observe(s,step,result)
                                if step['tool'] in ('check_keys','compare_samples'):
                                    s.setdefault('member_checks',[]).append(dict(round=s['rounds'],rule=step,result=result))
                            else:
                                raise ValueError('unknown action')
                        except Exception as exc:
                            result=dict(level='FAIL',error=type(exc).__name__,message=str(exc)[:600])
                        results[name]=result
                        log('step',tool=step.get('tool',kind),id=name,duration=time.monotonic()-t,
                            level=result['level'],repeat=result.get('repeat',False),cache_hit=result.get('cache_hit'),error=result.get('error'))
                    s['recent']=list(results.items())[-10:]
                    if any(r['level']=='FAIL' for r in results.values()):
                        raise ValueError('step failed')
            except (ValueError,KeyError,TypeError,OSError,subprocess.TimeoutExpired) as exc:
                key=signature([locals().get('a'),str(exc)])
                s['failures'][key]=s['failures'].get(key,0)+1
                s['recent']=(s['recent']+[dict(level='FAIL',message=str(exc)[:500])])[-10:]
                log('failure',fingerprint=key,error=type(exc).__name__,reason=str(exc)[:160] if isinstance(exc,ProtocolError) else 'action failed',
                    category='protocol' if isinstance(exc,ProtocolError) else 'execution',
                    position=getattr(exc,'pos',None))
                if isinstance(exc,ProtocolError):
                    if s['protocol_streak']>=3:
                        s.update(status='stalled',failure_type='protocol')
                elif s['failures'][key]>=3:
                    s['status']='stalled'
            if a is not None and s.get('history'):
                s['history'][-1]['result']=s['recent']
            persist()
        if left()<=0 and s['status']=='running':
            s['status']='timeout'
    except Exception as exc:
        s.update(status='error',error=type(exc).__name__)
        raise
    finally:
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


