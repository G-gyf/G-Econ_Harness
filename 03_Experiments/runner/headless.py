"""Separate, serial, one-process-per-task runner for official CLI tools."""
from pathlib import Path
import json,shutil,subprocess,time,os
from batch import select,save,summarize
from run import p,root,base,get,grade,digest
import compact

PROMPT=('Read TASK.md in the current directory and complete that task independently. '
        'Work only inside this directory. task.json is the equivalent machine-readable version. '
        'Run any required analysis and save every requested file under output. '
        'Do not edit the input files. Verify your submission before exiting.')

def cli(tool):
    if tool!='DeepSeek':raise ValueError('仅支持 DeepSeek Harness')
    path=shutil.which('dsh.cmd') or shutil.which('dsh')
    if not path:raise RuntimeError('找不到官方 dsh 命令。')
    return [path,'--profile','headless']

def preflight(tool):
    args=cli(tool)
    probe=args
    print('正在检查',*probe,flush=True)
    result=subprocess.run(probe+['--help'],capture_output=True,timeout=45)
    if result.returncode:
        print(result.stderr.decode('utf8','replace')[:750])
        raise RuntimeError('CLI 帮助检查失败，尚未提交题目。')
    if tool=='DeepSeek' and not os.environ.get('DEEPSEEK_API_KEY'):
        print('当前进程没有 DEEPSEEK_API_KEY。如使用其他凭据来源，请确认 headless 配置。')
    print('命令可用。帮助检查不代表账号、模型或文件权限可用。')
    return args

def execute(args,folder,home,k,timeout):
    # DSH may write model reasoning to stderr. Do not persist that stream.
    log=home/(k+'.stdout')
    try:
        base=Path.home()/'.dsh'/'sessions'
        save(home/(k+'.before.json'),[v.name for v in base.iterdir() if v.is_dir()])
    except OSError:pass
    with log.open('xb') as fp:
        print('正在执行',k,'本地输出日志',log,flush=True)
        proc=subprocess.Popen(args+[PROMPT],cwd=folder,stdin=subprocess.DEVNULL,stdout=fp)
        start=time.time()
        deadline=start+timeout
        seen={}
        def observe():
            for label,file in [('answer','answer.json'),('evidence','evidence.md'),('figure','figure.png'),('panel','panel.csv'),('keys','keys.csv'),('stats','stats.csv')]:
                if label in seen:continue
                try:
                    if (folder/'output'/file).stat().st_size:
                        seen[label]=round(time.time()-start,3)
                        save(home/(k+'.artifacts.json'),seen)
                except OSError:pass
        try:
            while True:
                observe()
                remaining=deadline-time.time()
                if remaining<=0:raise subprocess.TimeoutExpired(args,timeout)
                try:
                    rc=proc.wait(min(1,remaining))
                    observe()
                    return rc
                except subprocess.TimeoutExpired:pass
        except (subprocess.TimeoutExpired,KeyboardInterrupt):
            if os.name=='nt' and proc.poll() is None:
                subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],capture_output=True)
            elif proc.poll() is None:proc.kill()
            proc.wait(10)
            observe()
            raise

PANEL='1,3,8,9,30,38,47,55,66,100'

def trace(folder,home,r,recover=False):
    try:
        raw=subprocess.check_output(['node',str(Path(__file__).with_name('trace.cjs')),str(folder),str(r.get('started',0)),str(r.get('budget',0)),str(r.get('seconds',0))]+(['recover'] if recover else ['live',str(home/(r['id']+'.before.json'))]),stderr=subprocess.PIPE,timeout=30)
        data=json.loads(raw)
        from usage_cost import summarize_usage
        m=data['metrics']
        if m.get('trace')=='complete' and m.get('requests',0)>0:
            hit=m.get('cacheReadTokens',0);miss=m.get('inputTokens',0)
            if hit+miss+m.get('outputTokens',0)==m.get('totalTokens'):
                m['uncachedInputTokens']=miss
                m.update(summarize_usage([dict(prompt_tokens=hit+miss,prompt_cache_hit_tokens=hit,prompt_cache_miss_tokens=miss,completion_tokens=m['outputTokens'],total_tokens=m['totalTokens'])],m.get('model','')))
            else:m['usageMissing']=1
        else:m['usageMissing']=1
        save(home/(r['id']+'.usage.json'),m)
        observed=home/(r['id']+'.artifacts.json')
        if observed.exists():
            data['first_nonempty_s']=get(observed)
            for name in ('answer','evidence'):
                if name in data['first_nonempty_s']:r[name+'_seen_s']=data['first_nonempty_s'][name]
        r.pop('trace_error',None)
        save(home/(r['id']+'.trace.json'),data)
        r.update(data['metrics'])
    except (OSError,subprocess.SubprocessError,ValueError,KeyError) as exc:
        r['trace_error']=type(exc).__name__
        if getattr(exc,'stderr',None):
            r['trace_reason']=next((v[:140] for v in exc.stderr.decode('utf8','replace').splitlines() if v.startswith('Error:')),'session parse failed')
        r['trace']='unavailable'

def run(tool,name,ids,action,args=None,timeout=1200):
    import re
    if not re.fullmatch('[a-zA-Z0-9_-]+',name):raise ValueError('批次名格式错误')
    if tool=='WorkBuddy':
        import msvcrt
        home=p/'reports'/'compact'/tool/name
        home.mkdir(parents=True,exist_ok=True)
        with (home/'.wb.lock').open('a+b') as lock:
            lock.seek(0)
            try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            except OSError: raise ValueError('该批次已被占用，请不要重复启动')
            return _run(tool,name,ids,action,args,timeout)
    if tool=='DeepSeek' and name.lower()=='align_v5':
        import alignment
        if name!=alignment.BATCH:
            raise ValueError('请使用小写批次名 align_v5')
        alignment.collect(ids,timeout)
        try:
            return _run(tool,name,ids,action,args,timeout)
        finally:
            alignment.refresh()
    meta=p/'reports'/'compact'/tool/name/'batch.json'
    old='7dfb9199480c57604c298a07a202549dea3d70e949796678f20c7f197fc8a48f'
    if not meta.exists() or get(meta).get('version')!=old:
        return _run(tool,name,ids,action,args,timeout)
    # Restore the archived public rules only for this serial CLI invocation.
    import run as grading
    rules=get((p/'build_inputs')/'compact_7dfb9199_rules.json')
    current=compact.tasks
    token=grading.legacy_compact.set(True)
    try:
        compact.tasks={k:dict(t,rules=rules[k]) for k,t in current.items()}
        if compact.version()!=old:raise ValueError('历史题面校验失败，请使用新批次。')
        print('沿用旧版题库 7dfb9199，保留已有运行记录。')
        return _run(tool,name,ids,action,args,timeout)
    finally:
        compact.tasks=current
        grading.legacy_compact.reset(token)

def _run(tool,name,ids,action,args=None,timeout=1200):
    import re
    if not re.fullmatch('[a-zA-Z0-9_-]+',name):raise ValueError('批次名请用英文、数字、下划线或短横线。')
    home=p/'reports'/'compact'/tool/name
    dest=root/'exports'/'Compact'/tool/name
    home.mkdir(parents=True,exist_ok=True)
    signature={'version':compact.version(),'data':digest(p/'hashes.json'),'tool':tool,'prompt':PROMPT}
    meta=home/'batch.json'
    if tool=='WorkBuddy':
        import workbuddy
        if action=='grade':
            if not meta.exists(): raise ValueError('批次不存在')
            signature=get(meta)
            if signature['version']!=compact.version() or signature['data']!=digest(p/'hashes.json'):
                raise ValueError('题库或数据已变化')
        else:
            signature['wb']=workbuddy.config((args or workbuddy.preflight())[1],timeout)
    if meta.exists() and get(meta)!=signature:raise ValueError('题库或运行配置不一致，旧批次请保留，使用新批次。')
    save(meta,signature)
    for k in ids:
        state=home/(k+'.json');folder=dest/k
        r=get(state) if state.exists() else {}
        if action=='grade' and not r:continue
        if not r:
            if folder.exists():raise ValueError('目录已存在但没有运行记录，请换批次名。')
            compact.pack_one(k,folder)
            r=dict(id=k,status='ready',folder=str(folder))
            save(state,r)
        if action=='prepare':continue
        if action=='run':
            if tool=='WorkBuddy' and (r['status']=='running' or (r['status']=='stopped' and
                    (r.get('execution') in ('interrupted','timeout','unknown') or r.get('error')=='WB_NETWORK'))):
                if r['status']=='running' and time.time()-r['started']<timeout+60:
                    raise ValueError('可能仍在运行，请勿重复启动')
                r=workbuddy.archive(home,folder,k,r)
                save(state,r)
            if r['status']!='ready':
                print(k,'跳过已有记录',r['status'])
                continue
            compact.check(k,folder)
            if any((folder/'output').iterdir()):raise ValueError('已有提交，请选重新评分或换批次。')
            r.update(status='running',execution='running',started=time.time(),budget=timeout)
            save(state,r)
            try:
                if tool=='WorkBuddy':
                    import workbuddy
                    r['cli_version']=args[1]
                    rc=workbuddy.execute(args,folder,home,k,timeout,PROMPT)
                else:
                    rc=execute(args,folder,home,k,timeout)
                r.update(exit_code=rc,execution='completed' if rc==0 else 'failed')
                if rc:r['error']='CLI 退出码 '+str(rc)
            except (OSError,RuntimeError,subprocess.TimeoutExpired,KeyboardInterrupt) as exc:
                kind='interrupted' if isinstance(exc,KeyboardInterrupt) else 'timeout' if isinstance(exc,subprocess.TimeoutExpired) else 'failed'
                r.update(execution=kind,error=str(exc) or '用户中断')
            r.update(seconds=round(time.time()-r['started'],2))
            r['late']=r['seconds']>timeout
            save(state,r)
        if action=='grade' and r['status']=='ready' and not (folder/'output/answer.json').exists():continue
        if r.get('execution')=='running':r['execution']='unknown'
        for field in ('wrong','format','missing','checked','constraints','open_fields','review','grade_error'):r.pop(field,None)
        try:
            compact.check(k,folder)
            if (folder/'output/answer.json').is_file():
                result=grade(folder)
                r.update(result,grade='issues' if any(result[x] for x in ('wrong','format','missing')) else 'auto_ok')
            else:r['grade']='no_answer'
        except (ValueError,OSError,TypeError,KeyError,OverflowError,IndexError,RecursionError) as exc:
            r.update(grade='invalid',grade_error=str(exc))
        r['status']='stopped' if r.get('execution','completed')!='completed' or r.get('late') else r['grade']
        if tool=='WorkBuddy':
            wb=home/(k+'.wb.result.json')
            if wb.exists():
                u=get(wb);raw=u.get('usage') or {}
                for field,val in [('model',u.get('model')),('effort',u.get('effort')),('requests',u.get('modelCalls')),('calls',u.get('tool_calls')),('credits',u.get('credits')),('inputTokens',raw.get('input_tokens')),('cacheReadTokens',raw.get('cache_read_input_tokens')),('outputTokens',raw.get('output_tokens'))]:
                    if val is not None:r[field]=val
                r['totalTokens']=u.get('totalTokens')
                if r['totalTokens'] is None and raw.get('input_tokens') is not None:
                    r['totalTokens']=raw['input_tokens']+raw.get('output_tokens',0)
                r['tokenSource']=u.get('tokenSource','usage')
                r['uncachedInputTokens']=u.get('uncachedInputTokens')
            audit=home/(k+'.wb.audit.json')
            if audit.exists():r['wbAudit']=','.join(get(audit)['flags']) or 'ok'
            if r.get('error')=='WB_NETWORK':r['failure_type']='network'
        elif 'started' in r:trace(folder,home,r)
        save(state,r)
        summarize(home)
        print(k,r['status'],r.get('execution'),r['grade'],r.get('error',''),flush=True)
        if tool=='WorkBuddy' and action=='run' and r['status']=='stopped':
            print('WB 暂停。网络错误、中断和超时可同批续跑，其他异常请检查日志。')
            break
        if action=='run' and r.get('execution')=='failed' and r.get('failure_type')=='network':
            print('DSH 连接失败，已保存记录并暂停，恢复网络后续跑。失败题请单独补测。',flush=True)
            break
        if action=='run' and r.get('execution')=='interrupted':break
    summarize(home)
    print('题包目录',dest)

if __name__=='__main__':
    try:
        tool='DeepSeek'
        print('DEV03 · DeepSeek Harness / headless')
        action={'1':'check','2':'prepare','3':'run','4':'grade'}[input('1 检查命令    2 只生成    3 运行或续跑    4 重新评分 > ').strip()]
        args=preflight(tool) if action in ('check','run') else None
        if action!='check':
            name=input('批次名 [baseline_v2] > ').strip() or 'baseline_v2'
            ids=select(input('题号 ['+PANEL+']，可填范围或 all > ').strip() or PANEL)
            if action=='run':
                print(tool,len(ids),'题。将调用已配置模型，可能产生费用和数据传输。请确认数据授权与额度。')
                if input('输入 RUN 开始 > ').strip()!='RUN':raise SystemExit
            run(tool,name,ids,action,args)
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.TimeoutExpired) as exc:print('未完成',exc)
