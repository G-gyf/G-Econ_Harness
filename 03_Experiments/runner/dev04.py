"""DEV04 closed-book pilot. No paid execution before explicit RUN."""
from pathlib import Path
import hashlib,json,re,shutil,sys,tempfile,time
here=Path(__file__).resolve().parent
project=here.parents[1]
private=project/'01_Benchmark/evaluator/dev04_v3'
results=here.parent/'results/DEV04_v3'
sys.path.append(str(private))
from score_v3 import grade,keys
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def put(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
def read(p):return json.loads(p.read_text('utf-8-sig'))
def files(d):return {p.relative_to(d).as_posix():sha(p) for p in sorted(d.rglob('*')) if p.is_file()}
def prepare(k,d):
    src=private/'packages'/k
    manifest=read(private/'manifest.json')
    prefix='packages/'+k+'/'
    expected={n[len(prefix):]:v for n,v in manifest.items() if n.startswith(prefix)}
    if not expected or files(src)!=expected:raise ValueError('题包指纹不符')
    d.mkdir()
    shutil.copytree(src/'data',d/'data')
    (d/'output').mkdir()
    q=(src/'question.md').read_text('utf8')+'\n\n闭卷。只访问本题目录，禁止外部检索、跨题访问和修改输入。所有提交放在 output/ 下。以任务根目录为工作目录，run.py 可等价命名为 analysis.py。依赖说明可写在 evidence.md 中。'
    (d/'TASK.md').write_text(q,'utf8')
    put(d/'inputs.json',files(d/'data'))
    put(d/'task.json',dict(question=q,submission=dict(schema=dict(required=keys[k].split()),outputs=dict(answer='output/answer.json',evidence='output/evidence.md',analysis=['output/analysis.py']))))
def score(k,d):
    out=d/'output'
    if not (out/'answer.json').is_file():return {'status':'未交答案，待核查执行状态'}
    try:
        result=grade(k,read(out/'answer.json'),out)
        return result
    except (ValueError,TypeError,KeyError,OverflowError,OSError) as e:return dict(status='格式待复核',detail=str(e)[:200])
def invoke(agent,args,k,temp,log,record):
    import headless
    if agent=='EconHarness':
        import econ
        econ.launch(temp,log,record)
    else:
        if agent=='WorkBuddy':
            import workbuddy
            rc=workbuddy.execute(args,temp,log,k,record['budget'],headless.PROMPT,
                                 delivery_record=record if 'delivery_start' in record else None)
        else:
            record['started']=time.time()
            if 'delivery_start' in record:record['delivery_start']=record['started']
            try:rc=headless.execute(args,temp,log,k,record['budget'])
            finally:
                record['seconds']=time.time()-record['started']
                headless.trace(temp,log,record)
        record.update(exit_code=rc,execution='completed' if rc==0 else 'failed')
def run_one(agent,args,k,home,executor=invoke):
    log=home/k
    log.mkdir(parents=True)
    record=dict(id=k,budget=2400,execution='running',agent=agent)
    put(log/'run.json',record)
    start=time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix='l2exam_') as t:
            d=Path(t)/'task'
            prepare(k,d)
            before=files(d)
            record['inputs']=before
            try:executor(agent,args,k,d,log,record)
            finally:
                if any(p.is_symlink() or not p.resolve().is_relative_to(d.resolve()) for p in d.rglob('*')):raise ValueError('拒绝链接')
                if any(not (d/f).is_file() or sha(d/f)!=v for f,v in before.items()):raise ValueError('输入被修改')
                shutil.copytree(d/'output',log/'output')
                put(log/'objective.json',score(k,log))
                print(k,record['execution'],read(log/'objective.json'))
    except BaseException as exc:
        record.update(execution='interrupted' if isinstance(exc,KeyboardInterrupt) else 'error',detail=str(exc)[:250])
        raise
    finally:
        record['elapsed_s']=time.monotonic()-start
        put(log/'run.json',record)
def check():
    with tempfile.TemporaryDirectory() as tmp:
        for k in keys:
            d=Path(tmp)/k
            prepare(k,d)
            assert set(files(d))=={'TASK.md','task.json','inputs.json'}|{'data/'+n for n in read(d/'inputs.json')}
            assert read(d/'inputs.json')==files(d/'data')
            print(k,'OK')
def launch():
    import menu_ui as ui
    action=ui.ask('DEV04 v0.3',{'1':'离线检查','2':'导出题包','3':'新建批次','4':'查看成绩'})
    if action=='1':return check()
    if action not in ('2','3','4'):raise ValueError('操作无效')
    agent='manual' if action=='2' else ui.MODELS[ui.ask('选择模型',{i:ui.label(a) for i,a in ui.MODELS.items()})]
    name=input('批次名 > ').strip()
    if not re.fullmatch('[A-Za-z0-9_-]{1,60}',name):raise ValueError('批次名无效')
    home=results/agent/name
    if action=='4':
        for k in keys:
            if (home/k).is_dir():print(k,score(k,home/k))
        if not home.exists():raise ValueError('未找到批次')
        return
    ids=input('A01–05 B01–06 C01–08 D01–06 E01–05；题号空格分隔，首测 PILOT，全量 ALL > ').upper().strip()
    ids=list(keys) if ids=='ALL' else ('A01 B01 C01 D01 C05 D02 E01'.split() if ids=='PILOT' else ids.split())
    if not ids or len(set(ids))!=len(ids) or set(ids)-keys.keys():raise ValueError('题号无效或重复')
    if home.exists():raise ValueError('请用新批次，已保留原结果')
    if action=='2':
        home.mkdir(parents=True)
        for k in ids:prepare(k,home/k)
        print(home)
        return
    import headless,econ,workbuddy
    check()
    args={'DeepSeek':lambda:headless.preflight('DeepSeek'),'WorkBuddy':workbuddy.preflight,'EconHarness':econ.preflight}[agent]()
    print(ui.label(agent),ui.ids(ids),'每题 2400 秒，无系统沙箱。')
    if not ui.run_prompt():return
    home.mkdir(parents=True)
    put(home/'batch.json',dict(agent=agent,ids=ids,hashes={f.name:sha(f) for f in [Path(__file__),private/'manifest.json',private/'references.json',private/'score_v3.py']}))
    for k in ids:
        run_one(agent,args,k,home)
        if read(home/k/'run.json')['execution']!='completed':break
