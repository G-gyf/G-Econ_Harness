"""Offline controller adapter. Runs in a separate Python process for each invocation."""
import json, os, sys, time, traceback, hashlib
from input_storage import desktop_worker, check_space, input_size
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ENGINE=ROOT.parent/'02_EconHarness'/'src'
sys.path.insert(0,str(ENGINE))

def read(p,default=None):
    try:return json.loads(p.read_text('utf-8-sig'))
    except (FileNotFoundError,json.JSONDecodeError):return default

def save(p,value):
    temp=p.with_suffix('.writing')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
    os.replace(temp,p)

def locate(job):
    return next((job/'runs').glob('*/config.json'),job/'runs/none/config.json').parent

def verify(run=None):
    import core
    if Path(core.__file__).resolve()!=ENGINE/'core.py':
        raise RuntimeError('主内核路径不符')
    if run is not None:
        saved=read(run/'config.json')['source']
        current={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in ENGINE.glob('*.py')}
        if saved!=current:
            raise RuntimeError('任务暂停后内核已变化，请使用原版本恢复或新建任务')
    return core.VERSION

DEMO="""import csv,json,statistics
from pathlib import Path
rows=list(csv.DictReader(open('data/panel.csv',encoding='utf-8-sig')))
values=[float(r['sales']) for r in rows if r['sales']]
answer={'observations':len(rows),'valid':len(values),'missing':len(rows)-len(values),'mean':statistics.mean(values)}
Path('output/answer.json').write_text(json.dumps(answer),'utf8')
Path('output/evidence.md').write_text('示例数据 panel.csv｜销售额（万元）\\n\\n共 %d 条企业年度记录，%d 条有销售额。非空记录的算术平均值为 %.2f 万元。保留原值，未缩尾。'%(len(rows),len(values),answer['mean']),'utf8')
with open('output/summary.csv','w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=answer.keys());w.writeheader();w.writerow(answer)
print(answer)
"""
class DemoAgent:
    independent_review=True
    model='offline-scripted'
    def __call__(self,ctx,remaining):
        time.sleep(.55)
        if ctx.get('program_ready'):return dict(action='finish',stage='统计',major=False)
        if not ctx['history']:return dict(action='call_tool',tool='profile',args={'file':'panel.csv'},stage='统计',major=False)
        return dict(action='run_code',stage='统计',reason='保留原表，仅对销售额非空的记录计算均值。',major=True,code=DEMO)
    def chat(self,system,user,remaining):
        return json.dumps(dict(verdict='pass',fields=[],reason='离线流程演示，复核意见为模拟响应。'),ensure_ascii=False),'stop',{}

def register_tools(job,state):
    """Publish tool names only, never input names, arguments or generated code."""
    if state.get('status')!='checked':return
    for item in state.get('recipes',{}).values():
        if item['status']=='temporary':continue
        safe=item['status']=='validated' and set(item['steps'])<={'inventory','headers','profile','sheets','fields'}
        location=job.parent.parent/'tool_library'/('approved' if safe else 'candidates')
        location.mkdir(exist_ok=True,parents=True)
        key=hashlib.sha256('\n'.join(item['steps']).encode()).hexdigest()
        if key!=item['fingerprint']:continue
        dest=location/(key+'.json')
        if not dest.exists():
            import tempfile
            with tempfile.NamedTemporaryFile(dir=location,delete=False,mode='w',encoding='utf8') as f:
                json.dump(dict(steps=item['steps'],source=job.name,fingerprint=key,status=item['status']),f)
            os.replace(f.name,dest)

def approved_tools(job):
    library=job.parent.parent/'tool_library'/'approved'
    plans=[]
    for path in sorted(library.glob('*.json'))[:20]:
        data=read(path)
        if not isinstance(data,dict):continue
        steps=data.get('steps')
        if not isinstance(steps,list) or not 1<=len(steps)<=12:continue
        if not all(isinstance(k,str) and k in ('inventory','headers','profile','sheets','fields') for k in steps):continue
        if data.get('status')=='validated' and path.stem==data.get('fingerprint')==hashlib.sha256('\n'.join(steps).encode()).hexdigest():
            plans.append(steps)
    return plans

def run(job,cmd):
    import research_project
    cfg=read(job/'job.json')
    tracked='rule_version' in cfg
    try:
        run_task(job,cmd)
    except Exception:
        if tracked:research_project.finish(job,locate(job),'error')
        raise
    if tracked:
        root=locate(job)
        status='discussed' if (job/'discussion.json').is_file() else read(root/'state.json',{}).get('status','error')
        research_project.finish(job,root,status)

def run_task(job,cmd):
    verify(None if cmd=='start' else locate(job))
    import core, model, bench_worker
    cfg=read(job/'job.json')
    import conversation
    if cfg['kind']=='discussion':
        conversation.discuss(job,cfg,model.DeepSeek())
        return
    agent=DemoAgent() if cfg['kind']=='demo' else model.DeepSeek()
    if cfg['kind']!='demo':
        agent.actions=True
        agent.approved_tools=approved_tools(job)
    agent.independent_review=cfg['review']
    if cfg['kind']!='demo':
        if cmd=='start':
            if not conversation.attach(job,cfg,agent):return
        else:
            agent.session=conversation.Session(job.parent,cfg.get('parent'))
    import research_inputs, research_project
    if 'rule_version' in cfg:
        research_project.begin(job,cfg)
        agent.project_snapshot=research_project.snapshot(job,cfg)
    project=research_inputs.link_project(job,cfg)
    try:
        drive_job(job,cmd,agent,cfg,core,bench_worker,project is not None)
    finally:
        if project:
            root=locate(job)
            try:research_inputs.publish_index(project,job,root)
            finally:research_inputs.clean_cache(root)
    root=locate(job)
    if read(root/'state.json')['status']=='checked':
        publish_results(job,cfg,root)

def drive_job(job,cmd,agent,cfg,core,bench_worker,referenced):
    with desktop_worker(core,job/'runs',bench_worker.execute):
        if cmd=='start':
            check_space(job,2*input_size(job/'task/data'))
            core.start(job/'task',job/'runs',agent,mode=cfg['mode'],seconds=cfg['seconds'],replay=cfg['replay'],
                       benchmark=False,research_checks=True,reference_inputs=referenced)
        else:
            r=locate(job)
            if read(r/'state.json')['status']!='paused':raise RuntimeError('当前任务没有待审批动作')
            core.drive(r,agent,approve=cmd=='approve')

def publish_results(job,cfg,root):
    import conversation
    if cfg['kind']!='demo':
        conversation.complete(job)
    # Publication is derived from signed-off artifacts. Never change the candidate.
    try:
        import publication
        publication.publish(root)
    except Exception as exc:
        save(job/'publication_error.json',dict(error=str(exc)[:350]))
        traceback.print_exc()
    if cfg['kind']=='research':
        try:register_tools(job,read(root/'state.json'))
        except OSError as exc:save(job/'recipe_error.json',dict(error=str(exc)[:240]))

if __name__=='__main__':
    job=Path(sys.argv[1]).resolve()
    try:run(job,sys.argv[2])
    except Exception as e:
        save(job/'error.json',dict(error=type(e).__name__+' '+str(e)[:350]))
        traceback.print_exc()
        sys.exit(1)
