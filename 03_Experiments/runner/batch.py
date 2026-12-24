"""Serial DEV03 launcher. No model calls until the operator selects run."""
import csv, json, os, re, shutil, subprocess, time
from pathlib import Path
from external import prompt
from run import p, root, base, tasks, pack, grade, get, digest, check_inputs, files

def select(spec):
    if spec.lower()=='all':
        return list(tasks)
    ids=[]
    for part in spec.replace('，',',').upper().replace('Q','').split(','):
        bounds=[int(v) for v in part.split('-')]
        if len(bounds)>2 or not 1<=bounds[0]<=bounds[-1]<=100:
            raise ValueError('题号范围为 1-100')
        ids.extend(f'Q{i:02}' for i in range(bounds[0],bounds[-1]+1))
    return list(dict.fromkeys(ids))

def save(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),'utf8')
    tmp.replace(path)

def command(label):
    cfg=p/'agents.json'
    args=get(cfg).get(label) if cfg.exists() else None
    if not isinstance(args,list) or not args or not all(isinstance(x,str) for x in args):
        raise ValueError('未配置此 Agent。请在 evaluator/dev03/agents.json 中设置其命令行参数数组。')
    return args

def summarize(home):
    records=[get(f) for f in sorted((f for f in home.glob('Q*.json') if f.stem[1:].isdigit()),key=lambda f:int(f.stem[1:]))]
    cols=['id','status','execution','grade','seconds','budget','late','model','effort','trace','requests','inputTokens','cacheReadTokens','outputTokens','totalTokens','reasoningTokens','calls','tool_s','max_s','slowest','failures','web','trace_version','open_calls','repeat_commands','excel_hints','flagged_s','tool_union_s','shell_s','unattributed_s','late_calls','answer_seen_s','evidence_seen_s','trace_error','grade_error','format','wrong','missing','error','folder','review','checked','constraints','open_fields']
    if home.parent.name=='WorkBuddy':
        cols.extend(['credits','uncachedInputTokens','tokenSource','wbAudit','retries','cli_version'])
        archived=[get(f) for f in (home/'attempts').glob('*/*/Q*.json')]
        attempts=[r for r in records+archived if 'started' in r]
        known=[r['credits'] for r in attempts if isinstance(r.get('credits'),(float,int))]
        save(home/'wb_totals.json',dict(attempts=len(attempts),archived=len(archived),
             knownCredits=round(sum(known),6),missingCredits=len(attempts)-len(known)))
    if any('protocol_errors' in r for r in records):
        cols.extend(['failure_type','protocol_errors','code_errors','recoveries','protocol_s','scope_checks','first_code_ok','code_runs','model_s','first_candidate_s','after_candidate_s','recovery_round','recovery_path','excel_reads','excel_hits','repeated_reads','setup_s','script_s'])
    elif any('failure_type' in r for r in records):
        cols.append('failure_type')
    if any('candidate_rounds' in r for r in records):
        cols.extend(['candidate_rounds','api_retry_count','patch_count','restore_count','completion_review_count','review_continue_count'])
    if any('usageMissing' in r for r in records):
        from usage_cost import COLUMNS
        cols.extend(COLUMNS+['unit_conflicts','unexplained_revisions','dsml_empty_recovered'])
    if any('after_candidate_model_s' in r for r in records):
        cols.extend(['inspections','after_candidate_model_s','after_candidate_tokens','raw_rows_s','cached_rows_s',
                     'registry_rekeys','registry_pending','source_flags','source_reason_missing'])
    if any('archived_attempts' in r or 'table_reviews' in r for r in records):
        cols.extend(['archived_attempts','table_reviews','declared_variables'])
    temp=home/'summary.tmp'
    with temp.open('w',encoding='utf-8-sig',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=cols,extrasaction='ignore')
        w.writeheader()
        for r in records:
            w.writerow({k:'|'.join(map(str,v)) if isinstance(v,list) else v for k,v in r.items()})
    try:temp.replace(home/'summary.csv')
    except PermissionError:print('请关闭占用 summary.csv 的程序，单题记录已保存。')
    print('自动检查通过',sum(r['status']=='auto_ok' for r in records),'已记录',len(records),home/'summary.csv')

def launch(args,folder):
    argv=[x.replace('{task}',str(folder/'TASK.md')).replace('{start}',str(folder/'START.txt')).replace('{cwd}',str(folder)) for x in args]
    return subprocess.Popen(argv,cwd=folder,stdin=subprocess.DEVNULL)

def batch(label,name,ids,action='run',timeout=1200,poll=3):
    if not all(re.fullmatch('[A-Za-z0-9_-]+',v) for v in (label,name)):raise ValueError('工具及批次名只支持英文、数字、下划线和短横线')
    home=p/'reports'/'batches'/label/name
    out=root/'exports'/'DEV03_BATCH'/label/name
    home.mkdir(parents=True,exist_ok=True)
    print('汇总目录',home)
    if action=='summary':return summarize(home)
    args=command(label) if action=='run' else []
    meta=home/'batch.json'
    signature=dict(tool=label,version=digest(base/'tasks.json'),inputs=digest(p/'hashes.json'),command=args)
    if action=='run':
        if meta.exists() and get(meta)!=signature:raise ValueError('题库或工具配置已变化，请换批次名')
        save(meta,signature)
    for k in ids:
        state=home/(k+'.json')
        r=get(state) if state.exists() else {}
        if not r and action=='grade':continue
        if not r:
            folder=pack(k,'txt',label,parent=out)
            note=prompt+'\n本题工作目录为 '+str(folder)+'。所有路径以此为准。完成并关闭全部输出文件后，最后创建 output/DONE.txt，文件内容仅写 '+k+'。不要自行打开下一题。'
            (folder/'START.txt').write_text(note,'utf8')
            r=dict(id=k,folder=str(folder),status='ready')
            save(state,r)
        folder=Path(r['folder'])
        mark=folder/'output/DONE.txt'
        if action=='prepare':continue
        if action=='run' and r['status'] in ('auto_ok','issues','invalid'):continue
        print(k,folder,flush=True)
        def done():
            try:return mark.read_text('utf-8-sig').strip()==k
            except (OSError,UnicodeError):return False
        if action=='run' and not done():
            check_inputs(files(tasks[k],'txt'))
            proc=None
            if r['status'] in ('waiting','paused'):
                print('仍未收到完成标记。确认原会话已停止后才可重发。')
                choice=input('回车继续等待，输入 RETRY 另建题包重发，输入 STOP 停止 > ').strip()
                if choice=='RETRY':
                    state.rename(home/(f"old_{k}_{time.time_ns()}.json"))
                    return batch(label,name,ids[ids.index(k):],action,timeout,poll)
                if choice:return
            else:
                r.update(status='waiting',started=time.time())
                save(state,r)
                proc=launch(args,folder)
            until=time.monotonic()+timeout
            while not done():
                if (proc and proc.poll() not in (None,0)) or time.monotonic()>=until:
                    r.update(status='paused',error='工具异常退出或等待超时，未发下一题')
                    save(state,r);print(r['error']);break
                time.sleep(poll)
            if r['status']=='paused' and not done():break
        if not done() and action=='grade' and not (folder/'output/answer.json').exists():continue
        r.pop('error',None)
        if 'started' in r and 'seconds' not in r:r['seconds']=round(time.time()-r['started'],1)
        try:
            result=grade(folder)
            r.update(result,status='issues' if any(result[c] for c in ('format','wrong','missing')) else 'auto_ok')
        except (ValueError,OSError,TypeError,OverflowError,KeyError) as exc:
            r.update(status='invalid',error=str(exc))
        save(state,r);summarize(home)
        if r['status']=='invalid' and action=='run':
            print('提交不可解析，已暂停。检查文件后可用评分模式复核。');break
    summarize(home)

if __name__=='__main__':
    try:
        print('DEV03 批量测评    1 运行或续跑    2 只生成题包    3 批量评分    4 查看汇总')
        mode={'1':'run','2':'prepare','3':'grade','4':'summary'}[input('选择 > ').strip()]
        tool=input('自定义工具名 [Local] > ').strip() or 'Local'
        name=input('批次名 [first] > ').strip() or 'first'
        spec=input('题号，如 38,55,100 或 1-100 [all] > ').strip() or 'all'
        ids=select(spec)
        if mode=='run':
            print('将向所选工具逐题发出任务，可能使用云端额度。请先确认数据使用授权。')
            if input('输入 RUN 开始 > ').strip()!='RUN':raise SystemExit
        batch(tool,name,ids,mode)
    except KeyboardInterrupt:print('已停止调度，已发出的 Agent 可能仍在运行。')
    except (OSError,ValueError,KeyError) as exc:print('未完成',exc)

