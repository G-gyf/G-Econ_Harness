"""Second-layer course modules. Preserve legacy batches in separate result trees."""
from pathlib import Path
import re,sys,shutil,tempfile,time
import dev04 as old
from dev04 import read,put,sha,files
ROOT=old.project/'01_Benchmark/route_a/modules8'
sys.path.insert(0,str(ROOT))
from tasks16 import tasks,question
from judge_v2 import KEYS
from judge22 import score
from gold8 import DATA,A
BASE=old.here.parent
RESULTS=BASE/'results/Course8'
def select(s):
    text=s.strip().upper()
    if text in ('ALL','PILOT','全部'):return list(tasks)
    ids=[]
    for t in re.split(r'[，,、\s]+',text):
        m=re.fullmatch(r'T?(0?[1-9]|1[0-6])(?:-T?(0?[1-9]|1[0-6]))?',t)
        if not m:raise ValueError('题号无效 '+t)
        a,b=int(m[1]),int(m[2] or m[1])
        if a>b:raise ValueError('题号范围逆序')
        ids.extend(f'T{i:02}' for i in range(a,b+1))
    if len(set(ids))!=len(ids):raise ValueError('重复题号')
    return ids
def hashes():
    items=[Path(__file__),old.here/'launcher.py',old.here/'dev04.py',old.here/'headless.py',old.here/'workbuddy.py',old.here/'econ.py',
        *ROOT.glob('*.py'),old.here/'trace.cjs',old.here/'usage_cost.py',*(old.project/'02_EconHarness/src').glob('*.py'),*ROOT.glob('public/*.md'),A/'public/TASK.md',A/'grade.py',A/'reference.py',
        ROOT/'private/batch16/history.csv',A/'private/history.csv',A/'private/raw.csv',A/'private/diagnostics.json',ROOT/'manifest.json']
    return {p.relative_to(old.project).as_posix():sha(p) for p in items}
def prepare(k,d):
    manifest=read(ROOT/'manifest.json')
    d.mkdir()
    (d/'data').mkdir()
    for fn,h in manifest.items():
        if Path(fn).name!=fn:raise ValueError('输入名无效')
        dest=shutil.copyfile(DATA/fn,d/'data'/fn)
        if sha(dest)!=h:raise ValueError('题包指纹不符 '+fn)
    (d/'output').mkdir()
    q=question(k)+'\n\n'+(ROOT/'public/PROTOCOL.md').read_text(encoding='utf8')
    if k=='T01':q+='\n'+(ROOT/'public/T01_extra.md').read_text(encoding='utf8')
    (d/'TASK.md').write_text(q,encoding='utf8')
    put(d/'inputs.json',{'data/'+n:h for n,h in manifest.items()})
    extras=['requirements.txt']+(['panel.csv','unmatched.csv'] if k=='T01' else ['evidence.csv'])
    put(d/'task.json',dict(question=q,submission=dict(schema=dict(required=KEYS),
        outputs=dict(answer='output/answer.json',evidence='output/evidence.md',analysis=['output/analysis.py'],files=['output/'+v for v in extras]))))
def show(k,s):
    print(k,s.get('status'),str(s.get('subtotal','待核'))+'/90','格式',s.get('format_score','-'),'待核',s.get('pending',[]),'缺件',s.get('missing',[]),s.get('detail',''),flush=True)
def run_one(k,home,agent,args,executor=old.invoke):
    log=home/k
    log.mkdir()
    r=dict(id=k,budget=2400,agent=agent,execution='running')
    put(log/'run.json',r)
    start=time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix='course8_') as tmp:
            d=Path(tmp)/'task'
            prepare(k,d)
            r['inputs']=files(d)
            try:executor(agent,args,k,d,log,r)
            finally:
                if any(p.is_symlink() or not p.resolve().is_relative_to(d.resolve()) for p in d.rglob('*')):
                    raise ValueError('题目目录含外部链接')
                if any(not (d/f).is_file() or sha(d/f)!=h for f,h in r['inputs'].items()):
                    raise ValueError('输入已被修改')
                shutil.copytree(d/'output',log/'output')
                s=score(k,log/'output')
                put(log/'objective.json',s)
                show(k,s)
    except BaseException as exc:
        r.update(execution='interrupted' if isinstance(exc,KeyboardInterrupt) else 'error',detail=str(exc)[:240])
        raise
    finally:
        r['elapsed_s']=time.monotonic()-start
        put(log/'run.json',r)
    return r
def network_check():
    from openai import OpenAI
    import os
    # Same SDK, endpoint and inherited proxy. Metadata only, no inference.
    with OpenAI(api_key=os.environ['DEEPSEEK_API_KEY'],base_url='https://api.deepseek.com',max_retries=0,timeout=12) as client:
        for wait in (2,5,15,30,None):
            try:
                client.models.list()
                return
            except Exception as error:
                chain=[];e=error
                while e is not None and len(chain)<8:
                    chain.append(type(e).__name__)
                    e=e.__cause__ or e.__context__
                status=getattr(error,'status_code',None)
                print('API 预检',status,chain,flush=True)
                if wait is None or status in (400,401,402,403,404):raise ValueError('模型列表预检失败，未启动推理') from None
                time.sleep(wait)
def remaining(home,agent,frozen):
    b=read(home/'batch.json')
    if b['agent']!=agent or b['hashes']!=frozen:raise ValueError('执行代码或题包指纹变化，原批次保留，请使用新批次')
    todo=[]
    for k in b['ids']:
        if k not in tasks:raise ValueError('批次题号无效')
        log=home/k
        if not log.exists():todo.append(k);continue
        r=read(log/'run.json')
        if r.get('execution')=='completed':continue
        if log.is_symlink() or r.get('failure_type')!='network' or r.get('execution')=='running':raise ValueError(k+' 并非可恢复的网络失败')
        todo.append(k)
    return todo

def launch(agent,name,action):
    for k,row in tasks.items():print(k,row[0])

    home=RESULTS/agent/name
    resume=action=='1' and home.exists()
    ids=remaining(home,agent,hashes()) if resume else select(input('题号（如 1,9-16、T07 或 ALL）> '))
    if not ids:print('本批次已完成');return
    print(agent,name,','.join(ids))
    if action=='3':
        if not home.is_dir():raise ValueError('未找到批次')
        for k in ids:
            p=home/k/'objective.json'
            if p.exists():show(k,read(p))
            else:print(k,'无记录')
        return
    if action=='2':
        out=BASE/'exports/Course8'/agent/name
        out.mkdir(parents=True,exist_ok=False)
        for k in ids:prepare(k,out/k)
        print(out)
        return
    if action not in ('1','4'):raise ValueError('操作无效')
    if resume:print('仅续跑网络失败及未启动题，失败记录单独归档。')
    with tempfile.TemporaryDirectory() as tmp:
        for k in ids:
            prepare(k,Path(tmp)/k)
            print(k,'题包检查通过')
    if action=='4':return
    import headless,workbuddy,econ
    args={'DeepSeek':lambda:headless.preflight('DeepSeek'),'WorkBuddy':workbuddy.preflight,'EconHarness':econ.preflight}[agent]()
    print('每题 2400 秒，独立临时目录，非系统级沙箱。客观90分，格式3分，独立复现7分另验。')
    if input('确认数据授权及模型费用，输入 RUN 启动 > ').strip()!='RUN':return
    if agent=='EconHarness':network_check()
    if not resume:home.mkdir(parents=True,exist_ok=False)
    frozen=hashes()
    if resume:ids=remaining(home,agent,frozen)
    else:put(home/'batch.json',dict(agent=agent,ids=ids,version='course8-v2.2',hashes=frozen))
    for k in ids:
        if hashes()!=frozen:raise ValueError('批内版本已变化')
        if resume and (home/k).exists():
            archive=home/'network_attempts'/str(time.time_ns())
            archive.mkdir(parents=True)
            (home/k).rename(archive/k)
        if run_one(k,home,agent,args)['execution']!='completed':break
