"""DEV03 compact adapter for EconHarness. No paid calls except explicit run."""
import re,argparse,json,os,shutil,subprocess,sys,tempfile,time
from pathlib import Path
import compact
import econ_resume
from run import p,root,get,digest,grade
from batch import save,summarize,select

pilot=get(p/'Econ_v1_pilot.json')
folder=root/'exports/Compact/EconHarness'/pilot['batch']
reports=p/'reports/compact/EconHarness'/pilot['batch']
app=root/'harness'
worker=app/'bench_worker.py'

def check(k):
    path=folder/k
    compact.check(k,path)
    if folder.name==pilot['batch'] and digest(path/'TASK.md')!=pilot['tasks'][k]['task_sha256']:
        raise ValueError('pilot mismatch '+k)

def recovery(home,r):
    """Locate the newest intact snapshot. Never replace output or promote it to passed."""
    if r.get('failure_type')!='network' and r.get('execution') not in ('failed','interrupted','timeout'):
        return
    base=home/(r['id']+'.candidates')
    for n in reversed(r.get('candidate_rounds',[])):
        if type(n)!=int:
            continue
        try:
            item=get(base/f'{n}.json')
            hashes=item['artifacts']
            if item['round']!=n or not {'analysis.py','answer.json','evidence.md'}<=hashes.keys():
                continue
            folder=base/str(n)
            if (folder.is_symlink() or set(p.name for p in folder.iterdir())!=set(hashes)):
                continue
            if not all(Path(k).name==k and not (folder/k).is_symlink()
                       and (folder/k).is_file() and digest(folder/k)==v for k,v in hashes.items()):
                continue
            r['recovery_round']=n
            r['recovery_path']=str(folder)
            r['recovery_status']='needs_review'
            r['recovery_review']=item.get('review',{})
            return
        except (OSError,KeyError,ValueError,TypeError):
            continue


def metrics(d,home,r):
    events=[json.loads(x) for x in (d/'trace.jsonl').read_text('utf8').splitlines() if x.strip()]
    state=get(d/'state.json')
    steps=[x for x in events if x['event']=='step']
    usage=state['usage']
    if (d/'execution.jsonl').exists():
        runs=[json.loads(line) for line in (d/'execution.jsonl').read_text('utf8').splitlines() if line.strip()]
        reads=[x for run in runs for x in run['reads']]
        r.update(excel_reads=len(reads),excel_hits=sum(x['hit'] for x in reads),
                 repeated_reads=len(reads)-len({x['key'] for x in reads}),
                 **{k:round(sum(x[k] for x in runs),4) for k in ('process_s','script_s','setup_s')})
        for hit,name in [(True,'cached_rows_s'),(False,'raw_rows_s')]:
            r[name]=round(sum(x['read_s'] for x in reads if x['hit']==hit),4)
        save(home/(r['id']+'.execution.json'),runs)
    denial=d/'denials.log'
    r['denied_events']=sum(map(int,denial.read_text().split())) if denial.exists() else 0
    r.update(trace='available',trace_version='econ2',calls=len(steps),requests=sum(e['event']=='request' for e in events),
        failures=sum(x['level']=='FAIL' for x in steps),tool_s=round(sum(x['duration'] for x in steps),3),
        rounds=state['rounds'],controller=state['status'],model=get(d/'config.json')['model'],effort='high')
    for event in ('api_retry','patch','restore','completion_review','review_continue'):
        r[event+'_count']=sum(e['event']==event for e in events)
    r['candidate_rounds']=state.get('candidate_rounds',[])
    first=next((e for e in events if e['event']=='completion_review' and e.get('ready')),None)
    r['first_candidate_s']=round(r['budget']-first['remaining_s'],3) if first else None
    r['after_candidate_s']=round(max(0,r['seconds']-r['first_candidate_s']),3) if first else None
    r['inspections']=sum(e['tool']=='inspect_result' for e in steps)
    responses=[e for e in events if e['event']=='response']
    after=[e for e in responses if first and e['round']>first['round']]
    r['after_candidate_model_s']=round(sum(e.get('duration',0) for e in after),3) if first else None
    r['after_candidate_tokens']=None
    if (first and responses and len(responses)==len(usage) and
            all(isinstance(u,dict) and type(u.get('total_tokens')) is int and
                e.get('tokens')==u['total_tokens'] for e,u in zip(responses,usage))):
        r['after_candidate_tokens']=sum(e['tokens'] for e in after)
    r['registry_rekeys']=sum(e.get('resolution')=='rekeyed' for e in state.get('registry_audit',[]))
    r['registry_pending']=sum(e.get('resolution')=='needs_review' for e in state.get('registry_audit',[]))
    r['table_reviews']=sum(bool(x.get('table_review')) for x in state.get('lineage',[]))
    r['declared_variables']=sum(k.startswith('variable/') for k in state.get('research',{}))
    r['source_flags']=sum('source_review' in e for e in state.get('lineage',[]))
    r['source_reason_missing']=sum(e['event']=='source_review' and not e.get('finish_reason','').strip() for e in events)
    r['code_runs']=sum(e['tool']=='run_code' for e in steps)
    r['model_s']=round(sum(e.get('duration',0) for e in events if e['event']=='response'),3)
    for manifest in d.glob('candidate-*.json'):
        item=get(manifest)
        n=item['round']
        src=d/f'trial-{n}'/'output'
        dest=home/(r['id']+'.candidates')/str(n)
        dest.mkdir(parents=True,exist_ok=True)
        for file in src.iterdir():
            if file.is_file() and not file.is_symlink() and digest(file)==item['artifacts'].get(file.name):
                shutil.copyfile(file,dest/file.name)
        save(dest.parent/(str(n)+'.json'),item)
    rejected={e['round'] for e in events if e.get('category')=='protocol'}
    r['protocol_errors']=len(rejected)
    r['protocol_s']=round(sum(e.get('duration',0) for e in events
                              if e['event']=='response' and e['round'] in rejected),3)
    r['scope_checks']=sum(bool(e.get('scope_check')) for e in events if e['event']=='completion_review')
    r['first_code_ok']=next((e['level']!='FAIL' for e in steps if e['tool']=='run_code'),None)
    r['code_errors']=sum(e['tool']=='run_code' and e['level']=='FAIL' for e in steps)
    r['recoveries']=sum(e['event']=='recovered' for e in events)
    if state.get('failure_type'):
        r['failure_type']=state['failure_type']
    recovery(home,r)
    if r.get('recovery_round'):
        r['recovery_pending']=(state.get('recovery') or {}).get('pending') or (
            (state.get('completion_review') or {}).get('issues') or state.get('status'))
        print('运行未完成，保留待复核候选',r['recovery_round'],r['recovery_path'],flush=True)
    from usage_cost import summarize_usage
    r.update(summarize_usage(usage,r['model']))
    lineage=state.get('lineage',[])
    r['unit_conflicts']=sum('conflict' in x for entry in lineage for x in entry.get('unit_review',{}).values())
    r['unexplained_revisions']=sum(entry.get('candidate_revision',{}).get('reason_source')=='missing'
                                   for entry in lineage)
    r['dsml_empty_recovered']=sum(e['event']=='recovered' and e.get('reason')=='dsml_empty_params' for e in events)
    save(home/(r['id']+'.trace.json'),dict(events=events,usage=usage))
    for file in ('responses.jsonl','state.json','config.json','research.json','datasets.json','inputs.json','artifacts.json','dictionary.json','prompts.json'):
        if (d/file).is_file():
            shutil.copyfile(d/file,home/(r['id']+'.'+file))

def evaluate(path,r):
    for key in ('wrong','missing','format','grade_error','checked','constraints','open_fields','review'):
        r.pop(key,None)
    try:
        compact.check(r['id'],path)
        if (path/'output/answer.json').is_file():
            result=grade(path)
            r.update(result,grade='issues' if any(result[k] for k in ('wrong','format','missing')) else 'auto_ok')
        else:
            r['grade']='no_answer'
    except Exception as e:
        r.update(grade='invalid',grade_error=str(e))
    if r.get('execution')=='completed' and not r.get('late'):
        r['failure_type']={'issues':'answer','invalid':'grading','no_answer':'no_answer'}.get(r['grade'],'')
    elif r.get('failure_type') not in ('protocol','api','network'):
        r['failure_type']='timeout' if r.get('late') else ('code' if r.get('code_errors') else r.get('execution'))
    r['status']=r['grade'] if r.get('execution')=='completed' and not r.get('late') else 'stopped'

def launch(path,home,r,smoke=False):
    with tempfile.TemporaryDirectory(prefix='eh') as tmp:
        cwd=Path(tmp)
        shutil.copytree(path,cwd/'task',ignore=shutil.ignore_patterns('output'))
        (cwd/'private-test.txt').write_text('private')
        if 'delivery_start' in r:r['delivery_start']=time.time()
        start=time.monotonic()
        proc=subprocess.Popen([sys.executable,'-B','-X','utf8',str(worker),'smoke' if smoke else 'run',str(r['budget'])],
                              cwd=cwd,env=dict(os.environ,ECON_PROGRESS="1"),stderr=subprocess.PIPE)
        try:
            while True:
                remaining=r['budget']-(time.monotonic()-start)
                if remaining<=0:
                    raise subprocess.TimeoutExpired(proc.args,r['budget'])
                try:
                    _,err=proc.communicate(timeout=min(15,remaining))
                    break
                except subprocess.TimeoutExpired:
                    print(r['id'],'执行中，已用',round(time.monotonic()-start),'秒',flush=True)
            r.update(execution='completed' if proc.returncode==0 else 'failed',exit_code=proc.returncode)
            if proc.returncode:
                r['error']='worker failed; see controller state'
        except (subprocess.TimeoutExpired,KeyboardInterrupt) as exc:
            if os.name=='nt':
                subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],capture_output=True)
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            r['execution']='timeout' if isinstance(exc,subprocess.TimeoutExpired) else 'interrupted'
        r['seconds']=round(time.monotonic()-start,3)
        r['late']=r['seconds']>r['budget']
        for d in (cwd/'runs').glob('*'):
            for src in (d/'output').iterdir():
                if src.is_file() and not src.is_symlink() and src.resolve().parent==(d/'output').resolve():
                    copy=shutil.copy2 if 'delivery_start' in r else shutil.copyfile
                    copy(src,path/'output'/src.name)
            metrics(d,home,r)
            if r['execution']=='failed':
                state=get(d/'state.json')
                r['error']=state.get('error') or state.get('status') or 'worker failed'
                if state.get('recent'):
                    last=state['recent'][-1]
                    if isinstance(last,dict) and 'message' in last:
                        print('最近一次错误',last['message'][:200],flush=True)

def preflight():
    import openai,pandas,pyarrow,openpyxl
    if not os.getenv('DEEPSEEK_API_KEY'):
        raise RuntimeError('未检测到 DEEPSEEK_API_KEY')
    print(f'OpenAI SDK {openai.__version__} · 环境就绪')

def main(action,ids,name=None):
    global folder,reports
    name=name or pilot['batch']
    if not re.fullmatch('[a-zA-Z0-9_-]+',name):
        raise ValueError('批次名请用英文、数字、下划线或短横线')
    folder=root/'exports/Compact/EconHarness'/name
    reports=p/'reports/compact/EconHarness'/name
    if action in ('run','prepare','grade'):
        with econ_resume.writer(reports):
            return process(action,ids,name)
    return process(action,ids,name)


def process(action,ids,name):
    if name==pilot['batch'] and (compact.version()!=pilot['version'] or set(ids)-pilot['tasks'].keys()):
        raise ValueError('原试测批次已冻结，请换新批次名')
    if action in ('check','run'):
        preflight()
    if action in ('check','smoke') and name==pilot['batch']:
        for k in ids:
            check(k)
        print('已校验',len(ids),'题')
    if action=='check':
        return
    if action=='smoke':
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'Q01'
            compact.pack_one('Q01',path)
            r=dict(id='Q01',budget=90)
            launch(path,Path(tmp),r,True)
            evaluate(path,r)
            print('negative probe',r['status'],'denied',r.get('denied_events'))
            if r['status']!='issues' or not r.get('format',[]) and not r.get('wrong',[]):
                print(get(Path(tmp)/'Q01.state.json')['recent'])
                raise RuntimeError('smoke failed')
            if not r['denied_events']:
                raise RuntimeError('guard not exercised')
            # Positive and negative fixtures never enter the real worker or reports.
            import openpyxl
            answer={}
            for f in (path/'data').glob('*.xlsx'):
                book=openpyxl.load_workbook(f,read_only=True)
                headers=next(book.active.values)
                book.close()
                for field,marker in [('balance','A001101000'),('income','B001100000'),('cash','C001001000')]:
                    if marker in headers:
                        answer[field]=f.name
                        break
                else:
                    answer['basic']=f.name
            save(path/'output/answer.json',answer)
            evaluate(path,r)
            if r['status']!='auto_ok':
                raise RuntimeError('positive grading failed')
            save(Path(tmp)/'Q01.json',r)
            summarize(Path(tmp))
            r.update(execution='timeout')
            evaluate(path,r)
            if r['status']!='stopped':
                raise RuntimeError('timeout grading failed')
            print('PASS positive grading, negative grading, timeout status, guard, summary')
        return
    if action in ('prepare','run'):
        if action=='run' and not os.getenv('DEEPSEEK_API_KEY'):
            raise RuntimeError('missing DEEPSEEK_API_KEY')
        sig=dict(data=digest(p/'hashes.json'),version=compact.version(),
                 code={f.name:digest(f) for f in [Path(__file__),p/'run.py',p/'compact.py',p/'usage_cost.py',p/'batch.py',p/'econ_resume.py',*app.glob('*.py')]},budget=1200)
        if os.environ.get('ECON_INDEPENDENT_REVIEW')=='1':
            sig['independent_review']=True
        reports.mkdir(parents=True,exist_ok=True)
        meta=reports/'batch.json'
        if meta.exists() and get(meta)!=sig:
            raise ValueError('代码或题库已更新，原批次保留，请换新批次名')
        save(meta,sig)
    frozen=False
    plan=p/'reports/DEV03_alignment/plan.json'
    if action=='grade' and plan.exists():
        frozen=name in get(plan)['sources']
        if frozen:
            print('统一对照批次已冻结，本次仅核验，不覆盖原成绩。')
    for pos,k in enumerate(ids,1):
        print(f'[{pos}/{len(ids)}] {name} · {k}',flush=True)
        state=reports/(k+'.json')
        path=folder/k
        if action in ('prepare','run'):
            if not path.exists():
                compact.pack_one(k,path)
            check(k)
            if action=='prepare':
                print(k,'题包已就绪',path)
                continue
            if state.exists():
                archived=econ_resume.archive(reports,path)
                if not archived:
                    print(k,'skip recorded')
                    continue
                print(k,'已保留上次中断记录，重新开始本题',archived,flush=True)
            if any((path/'output').iterdir()):
                raise ValueError('existing submission '+k)
            r=dict(id=k,status='running',execution='running',budget=1200,folder=str(path),started=time.time())
            attempts=reports/'attempts'/k
            r['archived_attempts']=sum(1 for d in attempts.glob('*') if (d/state.name).is_file())
            save(state,r)
            try:
                launch(path,reports,r)
            except Exception as e:
                r.update(execution='failed',error=type(e).__name__)
        elif state.exists():
            r=get(state)
        else:
            continue
        before=r.get('status')
        evaluate(path,r)
        if frozen:
            print(k,'原成绩',before,'当前核验',r['status'],r.get('wrong',[]),r.get('grade_error',''))
            continue
        save(state,r)
        print(k,r['status'],r.get('failure_type',''),r.get('error',''),r.get('seconds','-'),'秒',r.get('totalTokens','-'),'Tokens',flush=True)
        summarize(reports)
        if action=='run' and (r['execution'] in ('interrupted','timeout') or (r['execution']=='failed' and r.get('failure_type')!='protocol')):
            if econ_resume.retry_reason(r):
                print('批次暂停。恢复后选择同一批次及原题号重新确认 RUN，已完成题自动跳过。',flush=True)
            break

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('action',choices=['check','smoke','run','grade','prepare'])
    cli.add_argument('--batch',default=pilot['batch'])
    cli.add_argument('--ids',default='')
    cli.add_argument('--confirm-live',action='store_true')
    a=cli.parse_args()
    ids=select(a.ids) if a.ids else list(pilot['tasks'])
    if a.action=='run' and not a.confirm_live:
        cli.error('paid cloud execution requires --confirm-live')
    main(a.action,ids,a.batch)
