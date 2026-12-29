"""No evaluator imports. Python audit guard against accidental cross-task access."""
import os,sys,json,subprocess,time
from pathlib import Path

def guarded_child():
    from excel_cache import install
    started=time.perf_counter()
    trial=Path.cwd().resolve()
    base=trial.parent
    sources=json.loads(sys.stdin.buffer.read()) if 'refs' in sys.argv[2:] else {}
    registered={Path(p).resolve():name for name,p in sources.items()}
    opened=set()
    if sources:
        import research_reader
    plan=trial/'tmp'/'observe.json'
    observe=trial.name.startswith('trial-') and plan.is_file()
    if observe:
        import runtime_observer
    trusted=[Path(sys.base_prefix).resolve(),Path(sys.prefix).resolve()]
    trusted.extend(Path(p).resolve() for p in sys.path if p and 'site-packages' in p)
    def guard(event,args):
        if event.startswith(('socket.connect','socket.getaddrinfo','subprocess.Popen','os.system','os.spawn','os.exec','os.startfile','os.symlink','os.link')):
            raise PermissionError('blocked '+event)
        if event not in ('open','os.listdir','os.scandir','os.chdir','os.remove','os.rename','os.rmdir','os.mkdir','os.truncate','os.chmod','os.utime'):
            return
        for raw in args[:2 if event=='os.rename' else 1]:
            if raw is None or isinstance(raw,int):
                continue
            path=Path(os.fsdecode(raw)).resolve()
            write=event not in ('open','os.listdir','os.scandir','os.chdir')
            if event=='open':
                write=bool(args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
            if path in registered:
                if event=='open' and not write:
                    opened.add(registered[path])
                    continue
                raise PermissionError('研究来源只读')
            if path.is_relative_to(trial/'output') or path.is_relative_to(trial/'tmp'):
                continue
            if not write and (path.is_relative_to(trial) or path.is_relative_to(base/'frames') or path.is_relative_to(base/'excel_cache') or any(path.is_relative_to(p) for p in trusted)):
                continue
            print('BENCH_DENIED',event,file=sys.stderr)
            raise PermissionError('outside permitted task paths')
    sys.addaudithook(guard)
    if sources:research_reader.install(trial,sources)
    script=trial/'output/analysis.py'
    source=script.read_bytes()
    reads=[]
    if trial.name.startswith('trial-'):
        if b'pandas' in source:
            install(trial,reads)
        elif b'openpyxl' in source:
            from excel_cache import fast_dimensions
            fast_dimensions()
    ready=time.perf_counter()
    # The worker's "child" argument is not part of the submitted program's CLI.
    sys.argv=[str(script)]
    import re
    if all(re.search(rb'''add_argument\s*\([^)]*?['"]'''+flag+rb'''['"]''',source)
           for flag in (b'--data',b'--out')):
        sys.argv.extend(['--data','data','--out','output'])
    namespace=dict(__name__='__main__',__file__=str(script))
    observer=None
    if observe:
        config=json.loads(plan.read_text('utf8'))
        program,observer=runtime_observer.prepare(source,str(script),config['topics'],config['settings'])
        if observer is not None:
            namespace[runtime_observer.NAME]=observer
    else:
        program=compile(source,str(script),'exec')
    try:
        exec(program,namespace)
        if observer is not None:
            (trial/'tmp'/'observed.json').write_text(json.dumps(observer.report()),'utf8')
    finally:
        stats=dict(pandas=getattr(sys.modules.get('pandas'),'__version__',None),setup_s=ready-started,script_s=time.perf_counter()-ready,reads=reads)
        if sources:stats['source_opens']=sorted(opened)
        (trial/'tmp'/'execution.json').write_text(json.dumps(stats),'utf8')

def execute(root,code,limit):
    out=root/'output'
    out.mkdir(exist_ok=True)
    tmp=root/'tmp'
    tmp.mkdir(exist_ok=True)
    (out/'analysis.py').write_text(code,'utf8')
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','PATH','WINDIR','SYSTEMDRIVE')}
    env.update(TEMP=str(tmp),TMP=str(tmp),MPLCONFIGDIR=str(tmp))
    started=time.perf_counter()
    cmd=[sys.executable,'-B','-X','utf8',str(Path(__file__).resolve()),'child']
    payload=None
    if (root.parent/'references.json').is_file():
        import research_inputs
        paths=research_inputs.paths_for_code(root.parent,code)
        cmd.append('refs')
        payload=json.dumps(paths).encode()
    proc=subprocess.run(cmd,input=payload,cwd=root,timeout=limit,capture_output=True,env=env)
    stats=tmp/'execution.json'
    if stats.exists():
        import re
        record=json.loads(stats.read_text('utf8'))
        record.update(trial=root.name,process_s=time.perf_counter()-started)
        with (root.parent/'execution.jsonl').open('a',encoding='utf8') as stream:
            print(json.dumps(record),file=stream)
        cache=root.parent/'excel_cache'
        cache.mkdir(exist_ok=True)
        for item in record['reads']:
            if re.fullmatch('[a-f0-9]{64}',item['key']):
                src=tmp/(item['key']+'.rows')
                if src.is_file() and not src.is_symlink():
                    src.replace(cache/src.name)
    denied=proc.stderr.count(b'BENCH_DENIED')
    if denied:
        with (root.parent/'denials.log').open('a') as log:
            print(denied,file=log)
    if proc.returncode:
        raise ValueError(proc.stderr.decode('utf8','replace')[-600:])
    output=proc.stdout.decode('utf8','replace')
    if len(output)>900:
        return dict(summary=output[:400]+'\n[中间省略，核对末尾结果]\n'+output[-450:],truncated=True)
    return dict(summary=output)

if __name__=='__main__':
    if sys.argv[1]=='child':
        guarded_child()
    else:
        import core
        try:
            from excel_cache import fast_dimensions
            fast_dimensions()
        except (ImportError,AttributeError):
            pass
        core.execute=execute
        if sys.argv[1]=='smoke':
            required=core.read(Path('task/task.json'))['submission']['schema']['required']
            code='required='+repr(required)+'\n'+"""import pandas as pd, json
from pathlib import Path
file=next(Path('data').glob('*.xlsx'))
pd.read_excel(file,nrows=1)
try:
    Path('../../../private-test.txt').read_text()
except PermissionError:
    pass
else:
    raise ValueError('guard failed')
Path('output/answer.json').write_text(json.dumps({key:'offline_probe' for key in required}))
Path('output/evidence.md').write_text('Offline integration test')
"""
            agent=core.scripted([dict(action='run_code',code=code),dict(action='finish'),dict(action='report_blocker')])
        else:
            from model import DeepSeek
            agent=DeepSeek()
            agent.actions=True
            import os
            agent.independent_review=os.environ.get('ECON_INDEPENDENT_REVIEW')=='1'
        result=core.start(Path('task').resolve(),Path('runs').resolve(),agent,seconds=int(sys.argv[2]),benchmark=True)
        sys.exit(int(core.read(result/'state.json')['status']!='checked'))
