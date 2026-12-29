"""Second-layer course modules. Preserve legacy batches in separate result trees."""
from pathlib import Path
import subprocess,json,re,sys,shutil,tempfile,time
import dev04 as old
from dev04 import read,put,sha,files
ROOT=old.project/'01_Benchmark/route_a/modules8'
sys.path.insert(0,str(ROOT))
from tasks30 import tasks,question
from judge_v2 import KEYS
from course8_grading import score, VERSION
import course8_delivery as delivery
import market27
import menu_ui as ui
from gold8 import DATA,A
BASE=old.here.parent
RESULTS=BASE/'results/Course8'
def select(s):
    text=s.strip().upper()
    if text in ('ALL','PILOT','全部'):return list(tasks)
    ids=[]
    for t in re.split(r'[，,、\s]+',text):
        m=re.fullmatch(r'T?(0?[1-9]|[12][0-9]|30)(?:-T?(0?[1-9]|[12][0-9]|30))?',t)
        if not m:raise ValueError('题号无效 '+t)
        a,b=int(m[1]),int(m[2] or m[1])
        if a>b:raise ValueError('题号范围逆序')
        ids.extend(f'T{i:02}' for i in range(a,b+1))
    if len(set(ids))!=len(ids):raise ValueError('重复题号')
    return ids
def hashes(agent='DeepSeek'):
    """Pin the Course8 runtime and the selected adapter only."""
    common = ('modules_runner.py','dev04.py','course8_increment.py','course8_delivery.py',
              'course8_resume.py','course8_review.py','course8_versions.py','course8_grading.py')
    modules = ('tasks','tasks16','tasks30','build16','gold8','gold16','gold30','gold_v2',
               'judge8','judge16','judge22','judge24','judge25','judge26','judge27',
               'judge271','judge272','judge30','judge_v2','market27','ols_v2','refit26',
               'upstream27','tail_evidence')
    items=[*(old.here/name for name in common),*(ROOT/(name+'.py') for name in modules),
        ROOT/'private/batch30/history.csv',ROOT/'private/batch30/daily.json',*(ROOT/'private/batch30/daily').glob('*'),
        *(ROOT/'private/market27').glob('*/*'),*ROOT.glob('public/*.md'),A/'public/TASK.md',A/'grade.py',A/'reference.py',
        ROOT/'private/batch16/history.csv',A/'private/history.csv',A/'private/raw.csv',A/'private/diagnostics.json',ROOT/'manifest.json']
    items.extend(p for p in ROOT.glob('judge*.py') if p not in items)
    extra={}
    if agent=='DeepSeek':
        items.extend(old.here/name for name in ('headless.py','trace.cjs','usage_cost.py'))
    elif agent=='WorkBuddy':
        items.append(old.here/'workbuddy.py')
        # dev04.invoke passes just the shared prompt from the DSH adapter.
        import ast, hashlib, headless
        path=old.here/'headless.py'
        values=[ast.literal_eval(node.value) for node in ast.parse(path.read_text('utf-8-sig')).body
                if isinstance(node,ast.Assign) and any(getattr(t,'id',None)=='PROMPT' for t in node.targets)]
        if values!=[headless.PROMPT]:raise ValueError('共享提示词已变化，请重启测评器')
        extra['03_Experiments/runner/headless.py#PROMPT']=hashlib.sha256(headless.PROMPT.encode()).hexdigest()
    elif agent=='EconHarness':
        items.append(old.here/'econ.py')
        items.extend(p for p in (old.project/'02_EconHarness/src').glob('*.py') if not p.name.startswith('test_'))
    else:raise ValueError('模型无效')
    return {**{p.relative_to(old.project).as_posix():sha(p) for p in items},**extra}

def prompt(k,legacy=False):
    if not legacy and k in market27.IDS:
        return (ROOT/'public'/(k+'_v27.md')).read_text('utf8')
    return question(k)

def prepare(k,d,*,legacy=False):
    manifest=read(ROOT/'manifest.json')
    extra=read(ROOT/'private/batch30/daily.json') if k=='T30' else {}
    if set(extra)&set(manifest):raise ValueError('日频文件重名')
    manifest.update(extra)
    d.mkdir()
    (d/'data').mkdir()
    for fn,h in manifest.items():
        if Path(fn).name!=fn:raise ValueError('输入名无效')
        src=ROOT/'private/batch30/daily' if fn in extra else DATA
        dest=shutil.copyfile(src/fn,d/'data'/fn)
        if sha(dest)!=h:raise ValueError('题包指纹不符 '+fn)
    (d/'output').mkdir()
    write_contract(k,d,manifest,legacy)

def write_contract(k,d,manifest,legacy):
    q=prompt(k,legacy)+'\n\n'+(ROOT/'public/PROTOCOL.md').read_text(encoding='utf8')
    if k=='T01':q+='\n'+(ROOT/'public/T01_extra.md').read_text(encoding='utf8')
    (d/'TASK.md').write_text(q,encoding='utf8')
    put(d/'inputs.json',{'data/'+n:h for n,h in manifest.items()})
    extras=['requirements.txt']+(['panel.csv','unmatched.csv'] if k=='T01' else ['evidence.csv'])
    put(d/'task.json',dict(question=q,submission=dict(schema=dict(required=KEYS),
        outputs=dict(answer='output/answer.json',evidence='output/evidence.md',analysis=['output/analysis.py'],files=['output/'+v for v in extras]))))
def show(k,s):
    value=s.get('subtotal')
    if s.get('delivery') and not s['delivery'].get('accepted'):
        print(k,'不计分',s['delivery'].get('reason',''),flush=True)
    elif value is None or s.get('pending') or s.get('missing'):
        issue=s.get('pending') or s.get('missing')
        status={'no_answer':'无答卷','invalid_answer':'答卷格式错误','scoring_error':'评分失败'}.get(s.get('status'),'待核')
        print(k,status,ui.ids(issue) if issue else s.get('detail',''),flush=True)
    else:
        print(f"{k}  客观 {value:.2f}/90  格式 {s.get('format_score','—')}/3",flush=True)

class BatchIntegrityError(ValueError):
    """An input, directory or service invariant has failed."""

def regrade_saved(k,folder,rec,*,engine=None):
    # Match the actual exported package, independent of batch name and metadata version.
    with tempfile.TemporaryDirectory(prefix='course8-check-') as tmp:
        for legacy in ([False,True] if k in market27.IDS else [False]):
            d=Path(tmp)/str(legacy)
            d.mkdir()
            manifest=read(ROOT/'manifest.json')
            if k=='T30':manifest.update(read(ROOT/'private/batch30/daily.json'))
            write_contract(k,d,manifest,legacy)
            if {**files(d),**read(d/'inputs.json')}==rec.get('inputs'):
                result=grade_saved(k,folder,legacy_market=legacy,engine=engine)
                if rec.get('execution') in delivery.CHECK_DELIVERY:
                    result['delivery']=delivery.assess(k,folder,rec,result)
                return result
    return dict(status='review',version=engine.VERSION if engine else VERSION,task_id=k,total=None,
                pending=['无法匹配原始题包指纹，禁止跨题版复评'])

def grade_saved(k,folder,*,legacy_market=False,engine=None):
    answer=folder/'answer.json'
    if not answer.is_file():return dict(status='no_answer',total=None)
    try:
        if not isinstance(read(answer),dict):raise ValueError('答案应为对象')
    except (ValueError,UnicodeError):
        return dict(status='invalid_answer',total=None)
    try:
        scorer=engine.score if engine else score
        result=scorer(k,folder,legacy_market=True) if legacy_market else scorer(k,folder)
        if result.get('version')!=(engine.VERSION if engine else VERSION):
            raise ValueError('评分器返回版本不匹配')
        json.dumps(result,allow_nan=False)
        return result
    except (MemoryError,PermissionError):
        raise
    except OSError as exc:
        if not isinstance(exc, FileNotFoundError):raise
        return dict(status='incomplete',detail=str(exc)[:160],total=None)
    except Exception as exc:
        return dict(status='scoring_error',detail=type(exc).__name__+': '+str(exc)[:160],total=None)

def collect(k,log,r):
    result=grade_saved(k,log/'output')
    if r.get('execution') in delivery.CHECK_DELIVERY:
        r.setdefault('delivery_receipt',delivery.receipt(k,log/'output',r))
        result['delivery']=delivery.assess(k,log/'output',r,result)
    put(log/'objective.json',result)
    r['grading']=result['status']
    if result.get('missing'):r['grading']='incomplete'
    if r['execution']=='completed' and result['status']=='no_answer':
        r['execution']='no_answer'
    show(k,result)

def run_one(k,home,agent,args,executor=old.invoke):
    log=home/k
    log.mkdir()
    r=dict(id=k,budget=2400,agent=agent,execution='running')
    put(log/'run.json',r)
    start=time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix='course8_') as tmp:
            d=Path(tmp)/'task'
            try:prepare(k,d)
            except Exception as exc:raise BatchIntegrityError('无法创建已冻结题包') from exc
            r['inputs']=files(d)
            delivery.start(r)
            try:
                executor(agent,args,k,d,log,r)
            except (subprocess.TimeoutExpired,TimeoutError):
                r.update(execution='timeout',failure_type='timeout')
            except ConnectionError as exc:
                r.update(execution='failed',failure_type='network',detail=type(exc).__name__)
            except (MemoryError,OSError):
                raise
            except Exception as exc:
                code=getattr(exc,'status_code',None)
                if code in (401,402,403,404):raise BatchIntegrityError('服务配置或账户错误 '+str(code)) from exc
                r.update(execution='error',detail=type(exc).__name__+': '+str(exc)[:160])
                if str(exc)=='WB_NETWORK':r.update(execution='failed',failure_type='network')
                elif str(exc).startswith('WB 未交卷'):r.update(execution='no_answer',failure_type='no_answer')
                elif isinstance(exc,ValueError):r.setdefault('failure_type','task')
            finally:
                if any(p.is_symlink() or not p.resolve().is_relative_to(d.resolve()) for p in d.rglob('*')):
                    raise BatchIntegrityError('题目目录含外部链接')
                if any(not (d/f).is_file() or sha(d/f)!=h for f,h in r['inputs'].items()):
                    raise BatchIntegrityError('输入已被修改')
                if r.get('execution') in delivery.CHECK_DELIVERY:
                    r['delivery_receipt']=delivery.receipt(k,d/'output',r)
                if (d/'output').is_dir():shutil.copytree(d/'output',log/'output')
                else:(log/'output').mkdir()
                collect(k,log,r)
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
    import course8_versions as versions
    if b['agent']!=agent:raise ValueError('模型错误')
    versions.check(b,frozen,full=True)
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
    if action=='1':
        import course8_resume
        return course8_resume.start(agent,name)

    home=RESULTS/agent/name
    if action=='3':
        import course8_resume
        return course8_resume.report(home,read(home/'batch.json'),save=False)
    ui.tasks(tasks)
    ids=select(input('题号  1,6,17-24 或 ALL > '))
    if not ids:raise ValueError('未选题')
    if action=='2':
        out=BASE/'exports/Course8'/agent/name
        out.mkdir(parents=True,exist_ok=False)
        for k in ids:prepare(k,out/k)
        print(out)
        return
    if action!='4':raise ValueError('操作无效')
    with tempfile.TemporaryDirectory() as tmp:
        for k in ids:
            prepare(k,Path(tmp)/k)
        print('检查通过',len(ids),'题')
