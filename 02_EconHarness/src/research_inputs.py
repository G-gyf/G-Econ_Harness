"""Opt-in research sources. Logical names are the only names exposed to the agent."""
import ast, csv, hashlib, json, re, shutil, zipfile
from pathlib import Path
from project import catalog, digest, save, replace_snapshot

def read(p, default=None):
    return json.loads(p.read_text('utf8')) if p.is_file() else default

def stamp(path):
    st=path.stat()
    return [st.st_size,st.st_mtime_ns,st.st_ino]

def register(folder, names, archives):
    folder=folder.resolve()
    entries={}
    for name in names:
        if Path(name).as_posix()!=name or '..' in Path(name).parts or Path(name).anchor:
            raise ValueError('无效输入名')
        entry=archives.get(name)
        path=folder/(entry[0] if entry else name)
        if not path.is_relative_to(folder) or path.resolve()!=path or not path.is_file():
            raise ValueError('输入路径失效 '+name)
        row=dict(source=str(path),stamp=stamp(path))
        if entry:
            archive,version,index,crc,size=entry
            if list(version)!=row['stamp']:raise ValueError('压缩包已变化，请刷新')
            row.update(index=index,crc=crc,size=size)
        entries[name]=row
    return dict(folder=str(folder),files=entries)

def checked(name,row):
    path=Path(row['source'])
    if path.resolve()!=path or not path.is_file() or stamp(path)!=row['stamp']:
        raise ValueError('来源已移动或变化，请重新选择 '+name)
    return path

def identity(row):
    return 'ref:'+hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest()

def inventory(root):
    result=catalog(root/'data')
    refs=read(root/'references.json')
    if refs:
        for name,row in refs['files'].items():
            if name in result:raise ValueError('输入重名 '+name)
            checked(name,row)
            result[name]=identity(row)
    return result

def refs_for(root):
    path=root/'references.json'
    if not path.is_file():
        if read(root/'config.json',{}).get('reference_hash'):raise ValueError('来源登记缺失')
        return {}
    cfg=read(root/'config.json',{})
    if cfg.get('benchmark') or cfg.get('reference_hash')!=digest(path):
        raise ValueError('来源登记已变化')
    return read(path)['files']

def member(z,row):
    info=z.infolist()[row['index']]
    if (info.CRC,info.file_size)!=(row['crc'],row['size']):
        raise ValueError('压缩成员变化')
    return info

def cache_path(root,name):
    return root/'source_cache'/(hashlib.sha256(name.encode()).hexdigest()[:20]+Path(name).suffix)

def materialize(root,name,row):
    path=checked(name,row)
    if 'index' not in row:return path
    dest=cache_path(root,name)
    if dest.resolve()!=dest.absolute():raise ValueError('缓存路径冲突')
    if not dest.exists():
        if shutil.disk_usage(root).free < row['size']+1024**3:
            raise ValueError('解压所选表空间不足，需另留 1 GiB')
        dest.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(path) as z, z.open(member(z,row)) as stream:
            tmp=dest.with_suffix('.partial')
            try:
                with tmp.open('xb') as out:shutil.copyfileobj(stream,out,1024**2)
                tmp.replace(dest)
            finally:tmp.unlink(missing_ok=True)
    return dest

def active(root):
    return read(root/'loaded.json',{})

def access(root,name,reason='按文件调用工具'):
    row=refs_for(root)[name]
    path=materialize(root,name,row)
    ledger=active(root)
    if name not in ledger:
        sha=digest(path)
        expected=read(root/'project_context.json',{}).get('hashes',{}).get(name)
        if expected and expected!=sha:raise ValueError('内容与项目指纹不一致，请重新登记来源 '+name)
        checked(name,row)
        ledger[name]=dict(sha256=sha,reason=reason[:300])
        save(root/'loaded.tmp',ledger)
        replace_snapshot(root/'loaded.tmp',root/'loaded.json')
    return path

def original_hash(name,row):
    path=checked(name,row)
    if 'index' not in row:return digest(path)
    with zipfile.ZipFile(path) as z,z.open(member(z,row)) as stream:
        h=hashlib.sha256()
        for block in iter(lambda:stream.read(1048576),b''):h.update(block)
    return h.hexdigest()

def verify(root, expected=None):
    refs=refs_for(root)
    if inventory(root)!=read(root/'inputs.json'):raise ValueError('输入清单变化')
    for name,item in (expected if expected is not None else active(root)).items():
        row=refs[name]
        sha=original_hash(name,row)
        if 'index' in row:
            cached=cache_path(root,name)
            if cached.exists() and digest(cached)!=sha:raise ValueError('缓存内容变化 '+name)
        if sha!=item['sha256']:raise ValueError('原表指纹变化 '+name)

def clean_cache(root):
    cache=root/'source_cache'
    if cache.is_dir() and cache.resolve()==cache.absolute():
        shutil.rmtree(cache)

def logical(root,path):
    try:return path.relative_to((root/'data').resolve()).as_posix()
    except ValueError:
        for name,row in refs_for(root).items():
            actual=cache_path(root,name) if 'index' in row else Path(row['source'])
            if path==actual:return name
        raise ValueError('未登记的研究来源')

def expected_hash(root,name,manifest):
    value=manifest.get(name)
    if isinstance(value,str) and value.startswith('ref:'):
        return active(root).get(name,{}).get('sha256')
    return value

def prefix(row,name,limit):
    path=checked(name,row)
    if 'index' in row:
        with zipfile.ZipFile(path) as z,z.open(member(z,row)) as f:return f.read(limit)
    with path.open('rb') as f:return f.read(limit)

def directory(root):
    refs=refs_for(root)
    fields={}
    for name,row in refs.items():
        ext=Path(name).suffix.lower()
        if ext not in ('.txt','.csv','.tsv'):continue
        raw=prefix(row,name,262144 if ext=='.txt' else 8192)
        if ext!='.txt':raw=raw.partition(b'\n')[0]
        try:text=raw.decode('utf-8-sig')
        except UnicodeError:text=raw.decode('gb18030','replace')
        if ext=='.txt':
            pairs=re.findall(r'(?m)^\s*(\w+)\s*\[([^\]\r\n]+)\]',text)
            if pairs:fields[name]=[k+' '+v[:80] for k,v in pairs]
        else:
            line=text.splitlines()[:1]
            if line:fields[name]=[s[:80] for s in next(csv.reader(line,delimiter=',' if ext=='.csv' else '\t'))]
    save(root/'field_index.json',fields)
    return fields

def observe_header(root,path,sheet,cols,start):
    name=logical(root,path)
    observed=read(root/'observed_headers.json',{})
    observed.setdefault(name,{})[str(sheet)]=dict(columns=list(cols),start=start)
    save(root/'observed_headers.json',observed)
    fields=read(root/'field_index.json',{})
    fields[name]=list(dict.fromkeys(fields.get(name,[])+list(map(str,cols))))
    save(root/'field_index.json',fields)

def find_fields(root,query='',offset=0):
    """按关键词查文件名和字段目录，query 为空时分页列出，offset 从 0 开始，不加载表体。"""
    fields=read(root/'field_index.json',{})
    hits=[]
    for name in refs_for(root):
        for label in fields.get(name) or ['']:
            if query.casefold() in (name+' '+label).casefold():hits.append([name,label])
    return dict(total=len(hits),matches=hits[offset:offset+30])

def load_tables(root,files,reason):
    """追加只读输入。files 为完整逻辑文件名或本次 D 编号列表，reason 说明本次用途。"""
    if not isinstance(files,list) or not files or not isinstance(reason,str) or not reason.strip():
        raise ValueError('需要文件列表及选表理由')
    refs=refs_for(root)
    ids={v:k for k,v in read(root/'project_context.json',{}).get('sources',{}).items()}
    files=[n if n in refs else ids.get(n) for n in files]
    if any(n not in refs for n in files):raise ValueError('只能选择已授权的文件')
    for name in files:access(root,name,reason)
    return dict(loaded=list(active(root)))

def paths_for_code(root,code):
    refs=refs_for(root)
    # For multiple sources, only literal read calls opt in. Dynamic paths use load_tables.
    literals=set()
    for call in ast.walk(ast.parse(code)):
        if not isinstance(call,ast.Call):continue
        fn=getattr(call.func,'attr',getattr(call.func,'id',''))
        if fn not in ('open','load_workbook','ExcelFile','read_text','read_bytes') and not fn.startswith('read_'):continue
        if fn=='open' and any(isinstance(a,ast.Constant) and isinstance(a.value,str)
                              and any(c in a.value for c in 'wax+') for a in call.args[1:2]):continue
        for node in [call.func,*call.args[:1]]:
            for value in ast.walk(node):
                if isinstance(value,ast.Constant) and isinstance(value.value,str):
                    literals.add(value.value.replace(chr(92),'/').removeprefix('./'))
    for name in refs:
        if 'data/'+name in literals or (len(refs)==1 and not active(root)):
            access(root,name,'程序直接引用')
    return {n:str(materialize(root,n,refs[n])) for n in active(root)}

def link_project(job,cfg):
    refs=read(job/'task/references.json')
    if not refs:return
    if not re.fullmatch('[0-9a-f]{32}',cfg['scope']):raise ValueError('无效科研项目')
    project=job.parent.parent/'projects'/cfg['scope']
    for sub in ('data','metadata','code','results','notes','archive'):
        (project/sub).mkdir(parents=True,exist_ok=True)
    save(project/'data'/(job.name+'.json'),refs)
    (project/'data'/'README.md').write_text('# 数据路径说明\n\n每个 JSON 对应一次研究任务。source 为原件路径，压缩成员按逻辑名和索引定位。请保留原件，变更后重新选取。此处不保存原表。\n','utf8')
    cfg['research_project']=str(project)
    save(job/'job.writing',cfg)
    replace_snapshot(job/'job.writing',job/'job.json')
    return project

def publish_index(project,job,run):
    if not project or not run.is_dir():return
    loaded=active(run)
    save(project/'metadata'/(job.name+'.json'),dict(question=read(job/'job.json')['text'],
         run=str(run),loaded=loaded,fields=read(run/'field_index.json',{}),
         status=read(run/'state.json',{}).get('status')))
    for sub,target in [('code',run/'output/analysis.py'),('results',run/'output')]:
        if target.exists():(project/sub/(job.name+'.txt')).write_text(str(target),'utf8')
