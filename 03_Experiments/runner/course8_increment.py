"""Build a self-contained mixed batch by verifying and rescoring unchanged submissions."""
from pathlib import Path
import shutil
import tempfile
import time
import modules_runner as m
import menu_ui as ui
from judge26 import submission_hash

BUDGET=2400


def current_inputs(k):
    manifest=m.read(m.ROOT/'manifest.json')
    if k=='T30':manifest.update(m.read(m.ROOT/'private/batch30/daily.json'))
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)
        m.write_contract(k,p,manifest,False)
        return {**m.files(p),**m.read(p/'inputs.json')}


def check_data():
    for folder,manifest in [(m.DATA,m.ROOT/'manifest.json'),
                            (m.ROOT/'private/batch30/daily',m.ROOT/'private/batch30/daily.json')]:
        for name,digest in m.read(manifest).items():
            if Path(name).name!=name or m.sha(folder/name)!=digest:
                raise ValueError('输入数据已变化 '+name)


def digest(folder):
    return dict(run=m.sha(folder/'run.json'),score=m.sha(folder/'objective.json'),
                output=submission_hash(folder/'output'))


def verify(home,batch):
    for k,expected in {**batch.get('submitted',{}),**batch.get('inherited',{})}.items():
        if k not in batch['ids'] or (home/k).resolve().parent!=home.resolve():
            raise ValueError('继承题号或目录异常')
        if digest(home/k)!=expected:
            raise ValueError(k+' 交卷记录或成绩已变化')


def candidate(src,agent,k,base):
    folder=src/k
    if k not in base['ids'] or not (folder/'run.json').is_file():return '无历史记录'
    if folder.resolve()!=src.resolve()/k or (folder/'run.json').is_symlink():
        raise ValueError(k+' 原记录路径异常')
    rec=m.read(folder/'run.json')
    if rec.get('id')!=k or rec.get('agent')!=agent:raise ValueError(k+' 模型或题号不匹配')
    if rec.get('execution')=='running':raise ValueError(k+' 仍在运行')
    if rec.get('inputs')!=current_inputs(k):return '题包变化'
    if rec.get('budget')!=BUDGET:return '时限不同'
    if rec.get('execution') not in ('completed',*m.delivery.CHECK_DELIVERY):return '未完成'
    if agent=='WorkBuddy':
        import workbuddy
        audit=folder/(k+'.wb.audit.json')
        meta=folder/(k+'.wb.result.json')
        if audit.exists() and m.read(audit).get('flags'):return '运行审计未通过'
        if meta.exists():
            cfg=m.read(meta)
            if cfg.get('model')!=workbuddy.MODEL or cfg.get('effort')!=workbuddy.EFFORT:return '模型配置不同'
            rec.update(model=cfg['model'],effort=cfg['effort'])
    output=folder/'output'
    if not output.is_dir():return '缺少答卷'
    if output.resolve()!=folder.resolve()/'output':raise ValueError(k+' 答卷路径异常')
    try:
        names=m.delivery.required(k,output)
    except (OSError,ValueError,AttributeError,TypeError):
        return '答卷无效'
    if not all((output/f).is_file() for f in names):return '交付缺件'
    return rec


def check_execution(base,agent):
    from course8_versions import split
    if base.get('agent')!=agent:
        raise ValueError('来源模型不匹配')
    current=split(m.hashes(agent))[0]
    pinned=base.get('execution_hashes')
    if not pinned or 'contracts' not in base:
        raise ValueError('旧批次无法独立核验执行版本，不能继承。请用操作 5 离线复评，或操作 1 新建批次')
    if pinned!=current or split(base.get('hashes',{}))[0]!=current:
        raise ValueError('执行版本变化，请用操作 1 新建批次，不能继承旧模型答卷')


def build(src,agent,stage):
    import course8_versions as versions
    base=m.read(src/'batch.json')
    check_execution(base,agent)
    if base.get('agent')!=agent or len(set(base['ids']))!=len(base['ids']):
        raise ValueError('来源批次模型或题号不匹配')
    if agent=='EconHarness' and src.name.lower()=='pilot_v6':raise ValueError('pilot_v6 已作废')
    verify(src,base)
    check_data()
    batch=dict(agent=agent,ids=list(m.tasks),version=m.VERSION,hashes=m.hashes(agent),
               mode='incremental',source_batch=src.name,source_version=base.get('version'),
               source_sha256=m.sha(src/'batch.json'),inherited={},planned_runs={},created=time.time())
    if base['execution_hashes']!=versions.split(batch['hashes'])[0]:
        raise ValueError('执行版本已变化')
    print('核对题包与答卷，按当前规则复评…',flush=True)
    for k in batch['ids']:
        rec=candidate(src,agent,k,base)
        if isinstance(rec,str):
            batch['planned_runs'][k]=rec
            continue
        origin=src/k
        dest=stage/k
        source_digest=submission_hash(origin/'output')
        with tempfile.TemporaryDirectory(dir=stage) as tmp:
            work=Path(tmp)/k
            shutil.copytree(origin/'output',work/'output')
            if submission_hash(work/'output')!=source_digest:raise ValueError(k+' 答卷复制不一致')
            result=m.regrade_saved(k,work/'output',rec)
            if rec['execution'] in m.delivery.CHECK_DELIVERY and not (result.get('delivery') or {}).get('accepted'):
                batch['planned_runs'][k]=(result.get('delivery') or {}).get('reason') or '未确认有效交付'
                continue
            if result.get('status') in ('no_answer','invalid_answer','wrong_task','incomplete') or result.get('missing'):
                batch['planned_runs'][k]='交付不完整'
                continue
            if result.get('version')!=m.VERSION or result.get('status') not in ('draft','review'):
                raise ValueError(k+' 复评失败 '+str(result.get('detail','')))
            lineage=dict(batch=src.name,task=k,agent=agent,run_sha256=m.sha(origin/'run.json'),
                         output_sha256=source_digest,source_version=base.get('version'))
            rec['lineage']=[*rec.get('lineage',[]),lineage]
            rec['grading']=result['status']
            m.put(work/'run.json',rec)
            m.put(work/'objective.json',result)
            work.rename(dest)
        batch['inherited'][k]=digest(dest)
    if batch['hashes']!=m.hashes(agent):raise ValueError('复评期间版本变化')
    if len(batch['ids'])!=len(batch['inherited'])+len(batch['planned_runs']):
        raise ValueError('题目数量不一致')
    versions.initialize(batch)
    batch['source_code']=versions.snapshot_code(stage,batch['hashes'])
    m.put(stage/'batch.json',batch)
    return batch


def launch(agent,source,target):
    import course8_resume as c
    src=c.home_of(agent,ui.name(source))
    c.check_name(agent,ui.name(target))
    home=src.parent/target
    base=m.read(src/'batch.json')
    check_execution(base,agent)
    from course8_versions import contract
    if set(base['ids'])==set(m.tasks) and all(base['contracts'][k]==contract(k) for k in base['ids']):
        raise ValueError('题包未变，请用操作 1 续跑或操作 5 原批复评')
    if home.exists() or home.resolve().parent!=src.parent.resolve():
        raise ValueError('请使用新批次名，续跑请选择操作 1')
    if agent=='EconHarness' and target.lower()=='pilot_v6':raise ValueError('pilot_v6 已作废')
    with tempfile.TemporaryDirectory(prefix='.increment-',dir=src.parent) as tmp:
        stage=Path(tmp)/'batch'
        stage.mkdir()
        batch=build(src,agent,stage)
        todo=list(batch['planned_runs'])
        ui.section(f'{ui.label(agent)}  ·  {src.name} → {home.name}  ·  {m.VERSION}')
        print(f"继承 {len(batch['inherited'])} 题  {ui.ids(batch['inherited'])}")
        print(f'补测 {len(todo)} 题  {ui.ids(todo)}')
        for reason in dict.fromkeys(batch['planned_runs'].values()):
            if reason!='题包变化':
                print('  '+reason+'  '+ui.ids(k for k in todo if batch['planned_runs'][k]==reason))
        if todo:
            print('每题限时 2400 秒，仅补测题调用模型。')
            option=input('SAVE 仅保存  |  RUN 确认授权与费用并补测  |  回车取消 > ').strip()
        else:
            option=input('SAVE 保存复评批次  |  回车取消 > ').strip()
        if option!='SAVE' and not (option=='RUN' and todo):return
        if batch['hashes']!=m.hashes(agent) or batch['source_sha256']!=m.sha(src/'batch.json'):
            raise ValueError('版本或来源批次已变化')
        verify(stage,batch)
        for k in batch['inherited']:
            origin=m.read(stage/k/'run.json')['lineage'][-1]
            if (m.sha(src/k/'run.json')!=origin['run_sha256'] or
                    submission_hash(src/k/'output')!=origin['output_sha256']):
                raise ValueError(k+' 来源答卷已变化')
        if home.exists():raise ValueError('新批次已存在')
        stage.rename(home)
    c.report(home,batch,display=False)
    if option=='RUN':
        return c.resume(agent,target,confirmed=True)
    print('已保存',home.name)
    if todo:print('操作 1 续跑补测题')
    else:print('操作 3 查看成绩')
