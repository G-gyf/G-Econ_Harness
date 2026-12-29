import base64, csv, os, re, shutil, subprocess, sys, threading, time, uuid, tempfile
from pathlib import Path
import psutil
from archives import Archives, Source
from input_storage import check_space
from runner import ROOT,read,save,locate,verify
import toolbox, conversation, research_inputs, research_project
PYTHON=Path(sys.executable).with_name('python.exe')
TYPES={'.csv','.tsv','.txt','.xlsx','.parquet','.dta','.md','.sav','.xls','.json'}
def allowed(p):
    return p.suffix.lower() in TYPES and p.name.lower() not in ('config.json','secrets.json','credentials.json')

def safe(folder,name):
    path=(folder/name).resolve()
    if not path.is_relative_to(folder.resolve()) or not path.is_file():raise ValueError('文件不可用')
    return path
def excerpt(p,n=80000):
    if not p.is_file():return ''
    with p.open('rb') as f:b=f.read(n+1)
    try:s=b[:n].decode('utf-8-sig')
    except UnicodeError:s=b[:n].decode('gb18030','replace')
    return s+('\n… 仅显示节选' if len(b)>n else '')
def live(job):
    info=read(job/'pid.json',{})
    try:
        proc=psutil.Process(info['pid'])
        if proc.create_time()==info['created'] and str(job) in proc.cmdline():return proc
    except (KeyError,psutil.Error):pass
def lines(p):
    if not p.exists():return []
    import json
    with p.open('rb') as f:
        f.seek(max(0,p.stat().st_size-160000))
        rows=[]
        for line in f:
            try:rows.append(json.loads(line))
            except (ValueError,UnicodeError):pass
        return rows[-300:]
def table(p,sheet=0):
    import pandas as pd
    ext=p.suffix.lower()
    sheets=[]
    if ext=='.xlsx':
        with pd.ExcelFile(p) as x:
            sheets=x.sheet_names
            df=x.parse(sheet_name=sheet,nrows=60,dtype=str)
    elif ext in ('.csv','.tsv'):
        for enc in ('utf-8-sig','gb18030'):
            try:
                df=pd.read_csv(p,encoding=enc,nrows=60,sep='\t' if ext=='.tsv' else ',',dtype=str)
                break
            except UnicodeError:
                if enc=='gb18030':raise
    elif ext=='.parquet':
        import pyarrow.parquet as pq
        df=next(pq.ParquetFile(p).iter_batches(batch_size=60)).to_pandas()
    elif ext=='.dta':
        with pd.read_stata(p,iterator=True) as x:df=x.read(60)
    else:raise ValueError('此格式仅支持作为任务输入')
    return dict(cols=list(map(str,df.columns)),rows=df.iloc[:,:80].fillna('').astype(str).values.tolist(),sheets=sheets)
class Service:
    def __init__(self,work=ROOT/'workspace'):
        self.work=work
        self.pending_scope=uuid.uuid4().hex
        self.jobs=work/'jobs'
        self.jobs.mkdir(parents=True,exist_ok=True)
        self.prefs=work/'prefs.json'
        self.base=None
        self.items={}
        self.archives=Archives()
        self.lock=threading.RLock()
        self.children={}
        self._runs=toolbox.Runs()
        self._notes=threading.RLock()
        self.restore=read(self.prefs,{})
        last=self.restore.get('folder','')
        if last and Path(last).is_dir():self.base=Path(last)
    def _job(self,key):
        if not re.fullmatch('[0-9a-f]{32}',key):raise ValueError('未知任务')
        return self.jobs/key
    def _scan(self):
        self.items={}
        self.archives=Archives()
        if self.base:
            for cur,dirs,files in os.walk(self.base):
                folder=Path(cur)
                dirs[:]=sorted(d for d in dirs if not d.startswith('.') and d not in ('node_modules','__pycache__','runtime','workspace') and not (folder/d).resolve().is_relative_to(ROOT) and (folder/d).resolve().is_relative_to(self.base) and not (folder/d).is_symlink() and not ((folder/d).stat().st_file_attributes & 1024))
                for f in sorted(files):
                    p=folder/f
                    if f.startswith(('.','~$')) or p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(self.base):continue
                    if p.suffix.lower()=='.zip':
                        self.items.update(self.archives.index(self.base,p,allowed))
                    elif allowed(p):
                        self.items[p.relative_to(self.base).as_posix()]=p.stat().st_size
        return dict(folder=str(self.base or ''),files=self.items,archives=self.archives.groups,warnings=self.archives.warnings,configured=bool(os.getenv('DEEPSEEK_API_KEY')),prefs=self.restore,engine=verify(),panels=toolbox.catalog(),controls=toolbox.controls(),formats=sorted(toolbox.FORMATS))
    def _folder(self,p):
        self.base=Path(p).resolve()
        self.restore['folder']=str(self.base)
        save(self.prefs,self.restore)
        return self._scan()
    def _input(self,name):
        if name not in self.items:raise ValueError('请从当前工作文件夹选择文件')
        if name in self.archives.entries:return self.archives.extract(self.base,name)
        return safe(self.base,name)
    def _source(self,name):
        p=self._input(name)
        return Source(self.base/name,p) if name in self.archives.entries else p
    def _launch(self,job,cmd):
        if live(job):raise ValueError('当前任务正在运行')
        with (job/'worker.log').open('ab') as log:
            p=subprocess.Popen([str(PYTHON),'-B','-X','utf8',str(ROOT/'app/runner.py'),str(job),cmd],cwd=job,creationflags=subprocess.CREATE_NO_WINDOW,stdout=log,stderr=log,stdin=subprocess.DEVNULL)
        self.children[job.name]=p
        save(job/'pid.json',dict(pid=p.pid,created=psutil.Process(p.pid).create_time()))
    def _start(self,a):
        kind=a['kind']
        if kind not in ('discussion','demo','research','continue','activate'):raise ValueError('任务类型无效')
        text=a['text'].strip()
        if kind=='demo':text='统计示例面板中销售额的非空均值和缺失数，输出明细依据。'
        if not text:raise ValueError('请输入问题')
        if kind not in ('demo','activate') and not os.getenv('DEEPSEEK_API_KEY'):raise ValueError('未检测到 DEEPSEEK_API_KEY，请配置后重新启动')
        names=list(dict.fromkeys(a.get('files',[]))) if kind=='research' else []
        if len(names)>50:raise ValueError('单次最多选取 50 份文件')
        if kind=='research' and not names:raise ValueError('请选择研究数据')
        if kind=='research':
            if any(n not in self.items for n in names):raise ValueError('请从当前工作文件夹选择文件')
            check_space(self.jobs,0)
            refs=research_inputs.register(self.base,names,self.archives.entries)
        if kind in ('research','continue') and not a.get('consent'):raise ValueError('请确认研究范围')
        mode=a.get('mode','M0')
        if mode not in ['M0','M1','M2']:raise ValueError('审批模式无效')
        job=self.jobs/uuid.uuid4().hex
        folder=str(self.base or '') if kind!='demo' else '内置示例'
        cfg=dict(kind=kind,title=text[:40],text=text,created=time.time(),folder=folder,files=names,mode=mode,review=bool(a.get('review',True)),replay=bool(a.get('replay',False)),seconds=min(7200,max(120,int(a.get('seconds',1200)))))
        if kind!='demo':
            parent=a.get('parent')
            if parent:
                prior=self._job(parent)
                run=locate(prior)
                if self._status(prior,run,read(run/'state.json',{})) in ('running','paused'):
                    raise ValueError('请等待当前任务结束')
            if kind in ('continue','activate') and not parent:raise ValueError('请先选择研究对话')
            cfg.update(conversation.link(self.jobs,parent,job,self.pending_scope))
            cfg['messages']=cfg['messages'][-11:]+[dict(role='user',content=text)]
            if not parent:self.pending_scope=uuid.uuid4().hex
        job.mkdir()
        if kind=='activate':
            conversation.activate(job,cfg,a['version'])
            research_project.begin(job,cfg)
            save(job/'job.json',cfg)
            research_project.finish(job,locate(job),'discussed')
            return job.name
        if kind=='discussion':
            pass
        else:
            task=job/'task'
            data=task/'data'
            data.mkdir(parents=True)
            if kind=='demo':
                shutil.copyfile(ROOT/'tests/panel.csv',data/'panel.csv')
                cfg.update(files=['panel.csv'],review=True,replay=True)
            elif kind=='research':
                save(task/'references.json',refs)
            (task/'TASK.md').write_text(text+'\n\n请依据 data 目录内的文件完成任务，输出非空 JSON 对象 output/answer.json，中文研究结论与证据 output/evidence.md，保留可复算程序 output/analysis.py。必要的表格保存为 CSV。明确样本、变量口径与限制。不得虚构数据。涉及样本筛选、缺失处理、关键变量或估计方法的决策标记 major=true。先用完整有效历史构造滞后、增长和差分再限制最终样本。','utf8')
            if kind in ('research','continue'):
                with (task/'TASK.md').open('a',encoding='utf8') as request:
                    request.write('\n为研究报告准备简洁的中文解读。answer.json 保留任务要求的结构，在允许时增加 title、conclusion、method、limitations。'
                                  'evidence.md 按需使用二级标题“核心结论”“研究设计”“数据与字段”“样本构造”“主要发现”“局限与未验证项”。'
                                  '先回答研究问题，说明经济含义，不重复抄录表格。关键数值取自同一计算结果，结果表按列保存为 CSV，汇总表优先命名 summary_results.csv。'
                                  '区分自行解释与实际核验，勿预判独立复核或交付验收。')
            save(task/'task.json',dict(submission=dict(outputs={})))
        if kind!='demo':research_project.begin(job,cfg)
        save(job/'job.json',cfg)
        self._launch(job,'start')
        return job.name
    def _status(self,job,r,s):
        if live(job):return 'running'
        if (job/'stopped').exists():return 'stopped'
        if (job/'error.json').exists():return 'error'
        if (job/'discussion.json').exists():return 'discussed'
        st=s.get('status','running')
        return 'interrupted' if st=='running' else st
    def _history(self):
        result=[]
        for p in self.jobs.glob('*/job.json'):
            job=p.parent
            c=read(p)
            if not c:continue
            r=locate(job)
            result.append(dict(id=job.name,thread=c.get('thread',job.name),status=self._status(job,r,read(r/'state.json',{})),**{k:c[k] for k in ['title','created','kind','folder']}))
        return sorted(result,key=lambda x:-x['created'])
    def _detail(self,job):
        c=read(job/'job.json')
        r=locate(job)
        s=read(r/'state.json',{})
        events=lines(r/'trace.jsonl')
        out=r/'output'
        paths={p.relative_to(out).as_posix():p.stat().st_size for p in out.rglob('*') if p.is_file() and p.resolve().is_relative_to(out.resolve())}
        trials=sorted([p for p in r.glob('trial-*/output/analysis.py') if p.parents[1].name[6:].isdigit()],key=lambda p:int(p.parents[1].name[6:]))
        code=trials[-1] if trials else out/'analysis.py'
        status=self._status(job,r,s)
        audit={k:s[k] for k in ['automatic_checks','member_checks','field_audit','research','approvals','candidate_rounds','completion_review','recent','history','reason','failure_type'] if k in s}
        if status in ('error','interrupted'):audit['worker']=excerpt(job/'worker.log',4000)
        publication_view=None
        publication_error=''
        if status=='checked':
            code=out/'analysis.py'
            try:
                import publication,report_view
                report,evidence=publication.build(r)
                publication_view=dict(kind=report['kind'],report=report_view.page(report,evidence,embedded=True),
                                      evidence=report_view.page(report,evidence,'evidence',embedded=True))
            except Exception as exc:
                publication_error=str(exc)[:350]
        session=None
        if c['kind']!='demo':
            session=conversation.Session(self.jobs,job.name).display()
        return dict(id=job.name,cfg=c,status=status,session=session,loaded=read(r/'loaded.json',{}),events=events,files=paths,pending=s.get('pending') if status=='paused' else None,
            publication=publication_view,publication_error=publication_error,
            review=s.get('independent_review'),audit=audit,stage=s.get('stage'),plan=s.get('plan'),elapsed=s.get('elapsed',0),rounds=s.get('rounds',0),
            tokens=sum((x or {}).get('total_tokens',0) or 0 for x in s.get('usage',[])+c.get('routing_usage',[])),discussion=read(job/'discussion.json'),error=read(job/'error.json',{}).get('error',''),
            evidence=excerpt(out/'evidence.md',12000),code=excerpt(code),answer=excerpt(out/'answer.json',12000))
    def _preview(self,p,sheet):
        if p.suffix.lower() in ('.py','.md','.json','.txt','.log'):return dict(text=excerpt(p))
        if p.suffix.lower() in ('.png','.jpg','.jpeg') and p.stat().st_size<12000000:return dict(img=base64.b64encode(p.read_bytes()).decode())
        return table(p,sheet)
    def _scope(self,a):
        if not a.get('parent'):return self.pending_scope
        job=self._job(a['parent'])
        cfg=read(job/'job.json')
        if not cfg or cfg['kind']=='demo':raise ValueError('未知研究对话')
        return cfg.get('scope',cfg.get('thread',job.name))
    def _tool(self,a):
        # Pin the workspace (including temporary zip members) before releasing
        # the service lock. A folder switch must never redirect a pending run.
        with self.lock:
            base,items,archives,scope=self.base,self.items,self.archives,self._scope(a)
            if 'folder' in a and str(base)!=a['folder']:
                raise ValueError('工作目录已变化，请重新选择数据')
        paths=[]
        def resolve(name):
            if name not in items:raise ValueError('请选择当前工作目录中的文件')
            if name in archives.entries:
                path=archives.extract(base,name)
                paths.append(Source(base/name,path))
            else:
                path=safe(base,name)
                paths.append(path)
            return path
        def record(result):
            with self._notes:conversation.note_tool(self.jobs,scope,paths,a,result)
        run=self._runs.execute(a.get('run') or uuid.uuid4().hex,resolve,a,record)
        return run if a.get('run') else run['result']
    def request(self,op,a=None):
        a=a or {}
        try:
            if op in ('scan','folder','input','start'):
                with self.lock:return dict(ok=True,value=self._handle(op,a))
            return dict(ok=True,value=self._handle(op,a))
        except Exception as e:return dict(ok=False,error=str(e)[:500] or type(e).__name__)
    def _handle(self,op,a):
        if op=='scan':return self._scan()
        if op=='folder':
            import webview
            p=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER,directory=str(self.base or ''))
            return self._folder(p[0]) if p else None
        if op=='preferences':
            self.restore.update({k:a[k] for k in ['seconds','review','replay','mode']})
            save(self.prefs,self.restore)
            return True
        if op=='new_session':
            self.pending_scope=uuid.uuid4().hex
            return True
        if op=='history':return self._history()
        if op=='start':
            with self.lock:return self._start(a)
        if op=='input':
            p=self._input(a['name'])
            sheet=int(a.get('sheet',0))
            if p.suffix.lower() in toolbox.FORMATS:
                scope=self._scope(a)
                start=a.get('start')
                if start is None:start=conversation.manual_start(self.jobs,scope,self._source(a['name']),sheet)
                result=toolbox.preview(p,sheet,start)
                if a.get('apply'):
                    with self._notes:conversation.note_tool(self.jobs,scope,[self._source(a['name'])],a)
                return dict(result,manual=bool(start))
            return self._preview(p,sheet)
        if op=='tool_progress':return self._runs.progress(a['run'])
        if op=='tool_export':
            import webview,json
            data=json.dumps(a['data'],ensure_ascii=False,indent=2,allow_nan=False)
            selected=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,save_filename='EconHarness-result.json',file_types=('JSON (*.json)',))
            if not selected:return False
            path=Path(selected if isinstance(selected,str) else selected[0])
            if path.suffix.lower()!='.json':raise ValueError('请使用 .json 扩展名')
            with path.open('x',encoding='utf8') as f:f.write(data)
            return True
        if op=='tool':return self._tool(a)
        job=self._job(a['id'])
        if not (job/'job.json').is_file():raise ValueError('找不到该任务')
        if op=='detail':return self._detail(job)
        if op=='project':return research_project.view(job)
        if op=='project_decision':
            with self.lock:
                s=research_project.view(job)
                for key,t in s['tasks'].items():
                    if t['status'] not in ('进行中','paused'):continue
                    active=self._job(key)
                    if live(active) or read(locate(active)/'state.json',{}).get('status')=='paused':
                        raise ValueError('请先完成或停止本项目中运行或待审批的任务')
                research_project.decision(job,a)
                return research_project.view(job)
        if op=='open_project':
            cfg=read(job/'job.json')
            project=self.work/'projects'/conversation.ident(cfg['scope'])
            if not project.is_dir() or project.resolve()!=project.absolute():raise ValueError('科研目录不可用')
            os.startfile(str(project))
            return True
        if op=='export_report':
            import publication
            root=locate(job)
            if self._status(job,root,read(root/'state.json',{}))!='checked':
                raise ValueError('仅支持已经验收的研究')
            os.startfile(str(publication.publish(root)))
            return True
        if op in ('approve','reject'):
            with self.lock:
                if read(locate(job)/'state.json',{}).get('status')!='paused':raise ValueError('当前没有待审批动作')
                self._launch(job,op)
                return job.name
        if op=='stop':
            with self.lock:
                proc=live(job)
                if proc:
                    children=proc.children(recursive=True)
                    proc.kill()
                    for child in children:
                        try:child.kill()
                        except psutil.NoSuchProcess:pass
                    (job/'stopped').touch()
                    if read(job/'job.json').get('research_project'):research_project.finish(job,locate(job),'stopped')
                return True
        out=locate(job)/'output'
        if op=='preview':return self._preview(safe(out,a['name']),int(a.get('sheet',0)))
        if op=='open':
            os.startfile(str(out if out.exists() else job))
            return True
        raise ValueError('未知操作')
