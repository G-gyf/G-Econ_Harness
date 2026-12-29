"""One desktop conversation owns one project. No global asset lookup."""
import json
import re
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from project import digest, replace_snapshot
import research_inputs as sources

MANAGEMENT='00_项目管理'
REGISTRY=MANAGEMENT+'/科研资产注册表.json'
FOLDERS={'原始数据':'01_原始数据','字段字典':'01_原始数据','参考资料':'08_参考文献',
         '中间数据':'02_中间数据','分析数据':'03_分析数据','代码':'04_研究代码',
         '结果':'05_研究结果','图表':'06_图表','报告':'07_研究报告'}
KINDS={'variable':'变量定义','sample':'样本范围','decision':'研究决策'}
SUBDIRS=set(FOLDERS.values())|{MANAGEMENT,'09_历史归档','data','metadata','code','results','notes','archive',
                              '05_研究结果/描述性统计','05_研究结果/基准回归','05_研究结果/稳健性检验'}

def location(jobs,scope):
    if not isinstance(scope,str) or not re.fullmatch('[0-9a-f]{32}',scope):
        raise ValueError('项目标识无效')
    path=jobs.resolve().parent/'projects'/scope
    if path.resolve()!=path:raise ValueError('项目目录路径冲突')
    return path

def safe(project,name):
    p=project/name
    if '..' in Path(name).parts or p.resolve()!=p or not p.is_relative_to(project):
        raise ValueError('项目文件路径冲突')
    return p

def write(project,name,data):
    path=safe(project,name)
    text=data if isinstance(data,str) else json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)
    temp=path.with_name(uuid.uuid4().hex+'.tmp')
    try:
        with temp.open('x',encoding='utf8') as f:f.write(text)
        replace_snapshot(temp,path)
    finally:temp.unlink(missing_ok=True)

def load(project,thread):
    state=sources.read(safe(project,REGISTRY))
    if state is not None and (state['thread']!=thread or state['scope']!=project.name):
        raise ValueError('不允许跨对话引用项目')
    return state

def render(p,s):
    active=s['confirmed']
    write(p,MANAGEMENT+'/项目说明.md',f"# {s['title']}\n\n本项目仅属于当前对话。原件保留在登记路径，程序和产物保留在 jobs。各目录的索引指向实际文件。未验收运行不作为正式成果。\n")
    write(p,MANAGEMENT+'/研究进度.md','# 研究进度\n\n'+'\n'.join(
        f"- {t['status']} · {t['question']} ({k})" for k,t in s['tasks'].items())+'\n')
    lines=['# 研究决策记录','','## 当前已确认','']
    lines.extend(f"- {k}　{r['definition']}" for k,r in active.items())
    lines.extend(['','## 变更历史',''])
    lines.extend(f"- v{r['version']} {r['action']} {r['key']}　{r['definition']}" for r in s['history'])
    write(p,MANAGEMENT+'/研究决策记录.md','\n'.join(lines)+'\n')
    for folder in set(FOLDERS.values()):
        items=[f"- {a['id']} · {a['name']} · {a['status']} · {a['path']}"
               for a in s['assets'].values() if FOLDERS[a['kind']]==folder]
        write(p,folder+'/资产索引.md','# '+folder.split('_',1)[1]+'\n\n'+'\n'.join(items)+'\n')
    write(p,'01_原始数据/数据路径说明.json',{k:dict(name=a['name'],**a['reference'])
          for k,a in s['assets'].items() if 'reference' in a})

@contextmanager
def update(project,cfg):
    for name in sorted(SUBDIRS):
        safe(project,name).mkdir(parents=True,exist_ok=True)
    # A process lock also covers the front end and independently launched workers.
    with closing(sqlite3.connect(safe(project,MANAGEMENT+'/.lock.sqlite'),timeout=15)) as lock:
        lock.execute('BEGIN IMMEDIATE')
        state=load(project,cfg['thread'])
        if state is None:
            state=dict(schema=1,thread=cfg['thread'],scope=project.name,title=cfg['title'],
                       assets={},tasks={},confirmed={},proposals={},history=[],version=0)
        yield state
        render(project,state)
        write(project,REGISTRY,state)
        lock.commit()

def source_kind(name):
    ext=Path(name).suffix.lower()
    if ext in ('.txt','.md','.json'):return '参考资料'
    return '原始数据'

def add_asset(state,uid,kind,name,path,job,**info):
    assets=state['assets']
    if uid not in assets:
        assets[uid]=dict(id=uid,kind=kind,name=name,path=str(path),tasks=[],version=1,
                         status='已登记',sha256=None,fields=[],parents=[],rows=None)
    row=assets[uid]
    if job not in row['tasks']:row['tasks'].append(job)
    row.update(info)
    return row

def register_sources(s,refs,job):
    ids={}
    for name,ref in refs.items():
        fingerprint=sources.identity(ref)
        old=[a for a in s['assets'].values() if a.get('reference',{}).get('source')==ref['source']
             and a['name']==name]
        same=next((a for a in old if a['fingerprint']==fingerprint),None)
        uid=same['id'] if same else 'D%04d'%(1+sum('reference' in a for a in s['assets'].values()))
        for a in old:
            if a['id']!=uid:a['status']='历史版本'
        row=add_asset(s,uid,source_kind(name),name,ref['source'],job,reference=ref,
                      fingerprint=fingerprint,size=ref.get('size',ref['stamp'][0]))
        if not same:row['version']=len(old)+1
        row['status']='已加载' if row['sha256'] else '已登记'
        ids[name]=uid
    return ids

def begin(job,cfg):
    """Freeze the rules for a turn before discussion, routing or execution."""
    p=location(job.parent,cfg['scope'])
    refs=sources.read(job/'task/references.json',{}).get('files',{})
    with update(p,cfg) as s:
        task=s['tasks'].setdefault(job.name,dict(question=cfg['text'],created=cfg['created'],
             status='进行中',version=s['version'],inputs={},loaded=[],outputs=[],rules=s['confirmed'].copy()))
        task['inputs'].update(register_sources(s,refs,job.name))
        cfg.update(research_project=str(p),rule_version=task['version'])
    return p

def snapshot(job,cfg):
    s=load(location(job.parent,cfg['scope']),cfg['thread'])
    t=s['tasks'][job.name]
    if s['version']!=t['version']:raise ValueError('项目口径已更新，请重新发起任务')
    from conversation import Session
    history=Session(job.parent,cfg.get('parent'))
    versions={prior.name:v for v,(prior,_,_) in history.versions.items()}
    outputs=[dict(id=a['id'],name=a['name'],kind=a['kind'],version=versions[a['tasks'][0]],
                  status=a['status'] if a['rule_version']==s['version'] else '口径待复核')
             for a in s['assets'].values() if 'reference' not in a and a['tasks'][0] in versions]
    return dict(version=t['version'],confirmed=t['rules'],sources=t['inputs'],outputs=outputs,
                hashes={n:s['assets'][uid]['sha256'] for n,uid in t['inputs'].items() if s['assets'][uid]['sha256']},
                fields={n:s['assets'][uid]['fields'] for n,uid in t['inputs'].items()
                        if s['assets'][uid]['fields']})

def brief(jobs,scope,thread):
    if not scope:return {}
    s=load(location(jobs,scope),thread)
    if not s:return {}
    return dict(version=s['version'],confirmed={k:r['definition'] for k,r in s['confirmed'].items()})

def decision(job,request):
    cfg=sources.read(job/'job.json')
    p=location(job.parent,cfg['scope'])
    with update(p,cfg) as s:
        if request.get('version')!=s['version']:raise ValueError('口径已更新，请刷新项目')
        action=request.get('action')
        name=request.get('name','').strip()
        kind=request.get('kind')
        definition=request.get('definition','').strip()
        if kind not in KINDS or not 1<=len(name)<=100 or any(x in name for x in '/\r\n'):
            raise ValueError('请填写有效的口径名称')
        key=kind+'/'+name
        previous=s['confirmed'].get(key)
        if action=='撤销':
            if not previous:raise ValueError('没有可撤销的口径')
            definition=previous['definition']
            del s['confirmed'][key]
        elif action=='确认' and 1<=len(definition)<=2000:
            if previous and definition==previous['definition']:raise ValueError('口径未改变')
            s['confirmed'][key]=dict(definition=definition,reason='用户在项目内确认',origin='user',
                approved=True,revision=s['version']+1)
        else:raise ValueError('请填写需要确认的定义（最多 2000 字）')
        s['version']+=1
        s['proposals'].pop(key,None)
        s['history'].append(dict(version=s['version'],key=key,definition=definition,job=job.name,
                                 action=action,at=time.time(),previous=previous))

def check_updates(state,updates):
    for key,item in list(updates.items()):
        prior=state.get('project_rules',{}).get(key)
        if prior and prior['definition']!=item['definition']:
            raise ValueError('与项目已确认口径冲突：'+key+'。沿用原定义，或请用户在项目中修订。')
        if prior:updates.pop(key)

def paired_fields(name,fields):
    stem=Path(name).with_suffix('').as_posix()
    for key in (stem+'.txt',stem+'[DES][xlsx].txt'):
        if key!=name and key in fields:return fields[key]
    return []

def matches(context,fields,query):
    """Rank metadata only. Never pre-open tables based on this score."""
    query=query.casefold()
    tokens=set(re.findall(r'(?=([\u4e00-\u9fff]{2}))',query))
    tokens.update(re.findall(r'[a-z_][a-z_0-9]{2,}',query))
    ranked=[]
    for name,uid in context['sources'].items():
        labels=fields.get(name,[])+paired_fields(name,fields)
        found=[]
        for label in labels:
            text=label.casefold()
            if any(t in text for t in tokens):
                exact=any(len(part)>1 and part in query for part in text.split())
                found.append((int(exact),label))
        found.sort(key=lambda x:-x[0])
        hits=sorted(t for t in tokens if t in name.casefold())
        if not hits and not found:continue
        weight=len(hits)*2+sum(1+3*e for e,_ in found[:4])
        ranked.append((weight,dict(id=uid,file=name,terms=hits[:5],fields=[f for _,f in found[:5]])))
    return [item for _,item in sorted(ranked,key=lambda x:-x[0])[:8]]

def search_assets(root,query='',offset=0):
    """查本次授权的来源与对话历史成果，query 可填资产编号、文件名或字段，offset 每页加 15。历史结果仅供回查。"""
    if not isinstance(query,str) or type(offset)!=int or offset<0:raise ValueError('无效查询')
    ctx=sources.read(root/'project_context.json')
    fields=sources.read(root/'field_index.json',{})
    query=query.casefold()
    rows=[]
    for name,uid in ctx['sources'].items():
        cols=fields.get(name,[])+paired_fields(name,fields)
        hits=[x for x in cols if query in x.casefold()]
        if hits or query in (uid+' '+name).casefold():
            rows.append(dict(id=uid,file=name,fields=(hits or cols)[:8],available=True))
    rows.extend(dict(item,available=False) for item in ctx['outputs']
                if query in (item['id']+' '+item['name']+' '+item['kind']).casefold())
    return dict(total=len(rows),matches=rows[offset:offset+15])

def output_kind(name):
    ext=Path(name).suffix.lower()
    if ext in ('.py','.r','.do','.ipynb'):return '代码'
    if ext in ('.png','.svg','.jpg','.jpeg','.webp'):return '图表'
    if ext in ('.html','.pdf','.docx','.md'):return '报告'
    if Path(name).stem.lower() in ('analysis_data','final_sample','analysis_sample','分析样本','最终样本'):
        return '分析数据'
    return '结果'

def produced(s,t,job,kind,name,path,sha,**facts):
    row=next((a for a in s['assets'].values() if a['path']==str(path) and a['sha256']==sha),None)
    uid=row['id'] if row else 'A%04d'%(len(s['assets'])+1)
    add_asset(s,uid,kind,name,path,job,sha256=sha,status='已验收',rule_version=t['version'],**facts)
    if uid not in t['outputs']:t['outputs'].append(uid)
    return uid

def finish(job,run,status):
    cfg=sources.read(job/'job.json')
    p=location(job.parent,cfg['scope'])
    state=sources.read(run/'state.json',{})
    loaded=sources.active(run)
    fields=sources.read(run/'field_index.json',{})
    with update(p,cfg) as s:
        t=s['tasks'][job.name]
        t.update(status=status,loaded=list(loaded),run=str(run) if run.is_dir() else None)
        headers=sources.read(run/'observed_headers.json',{})
        for name,uid in t['inputs'].items():
            row=s['assets'][uid]
            sheets=headers.get(name)
            if sheets:row.setdefault('sheets',{}).update(sheets)
            if name in fields:
                row['fields']=fields[name]
                if name.lower().endswith('.txt'):row['kind']='字段字典'
            if name in loaded:
                row.update(sha256=loaded[name]['sha256'],status='已加载',reason=loaded[name]['reason'])
            if row['kind']=='原始数据':
                paired=paired_fields(name,fields)
                if paired:row['dictionary_fields']=paired
        if status!='checked' or state.get('status')!='checked':return
        if t['version']!=s['version']:raise ValueError('项目口径变化，结果待复核')
        for key,item in state.get('research',{}).items():
            if key not in s['confirmed'] and item.get('origin')=='model':
                s['proposals'][key]=dict(definition=item['definition'],reason=item['reason'],job=job.name)
        datasets=sources.read(run/'datasets.json',{})
        frames={}
        for name,ds in datasets.items():
            path=run/'frames'/ds['path']
            if not path.is_relative_to(run/'frames') or path.resolve()!=path.absolute() or not path.is_file() or digest(path)!=ds['sha256']:continue
            parents=[frames[x] for x in ds['parents'] if x in frames]
            src=ds['parameters'].get('file')
            if src in t['inputs']:parents.append(t['inputs'][src])
            frames[name]=produced(s,t,job.name,'中间数据',name,path,ds['sha256'],parents=parents,
                    operation=ds['operation'],fields=ds['columns'],rows=ds['rows'],status_note='工具生成，未单独验收')
            s['assets'][frames[name]]['status']='中间产物'
        verified=sources.read(run/'artifacts.json',{})
        lineage=state.get('lineage') or [{}]
        for name,sha in verified.items():
            path=run/'output'/name
            if not path.is_relative_to(run/'output') or path.resolve()!=path.absolute() or not path.is_file() or digest(path)!=sha:
                raise ValueError('登记前交付文件变化 '+name)
            produced(s,t,job.name,output_kind(name),name,path,sha,rows=lineage[-1].get('output_rows',{}).get(name),
                     program='analysis.py',available_sources=[t['inputs'][n] for n in loaded if n in t['inputs']])
        for name in ('report.html','report.md','evidence.html'):
            path=run/'publication'/name
            if path.is_file() and path.resolve()==path.absolute():
                produced(s,t,job.name,'报告',name,path,digest(path),program='publication')

def view(job):
    cfg=sources.read(job/'job.json')
    p=location(job.parent,cfg['scope'])
    s=load(p,cfg['thread'])
    if not s:raise ValueError('此历史任务没有项目台账')
    for a in s['assets'].values():
        if 'reference' in a and a['status']!='历史版本':
            try:sources.checked(a['name'],a['reference'])
            except (ValueError,OSError):a['status']='来源变化'
        elif 'reference' not in a:
            if not Path(a['path']).is_file():a['status']='文件缺失'
            elif a['rule_version']!=s['version']:a['status']='口径待复核'
    return s
