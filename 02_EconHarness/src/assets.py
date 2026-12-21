"""Local, read-only asset discovery and opt-in versioned indexing."""
import argparse,json,os,stat,uuid,shutil
from pathlib import Path
from project import digest,save
from delivery import standard_outputs

GROUPS={'data_raw':'.xlsx .csv .tsv .parquet .xls .dta .txt',
        'code':'.py .r .do .ipynb','word':'.doc .docx .tex',
        'literature':'.pdf .bib','results':'.png .svg .jpg .pptx'}
DIRS=set(GROUPS)|set('data_intermediate data_analysis metadata notes archive'.split())

def link(p):
    return p.is_symlink() or bool(getattr(p.lstat(),'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT)

def scan(root):
    root=root.resolve(strict=True)
    if not root.is_dir() or root==Path(root.anchor):
        raise ValueError('请选择具体项目目录')
    records=[]
    def fail(e):
        raise e
    for folder,dirs,files in os.walk(root,onerror=fail):
        dirs[:]=sorted(d for d in dirs if not d.startswith('.') and d not in
            ('__pycache__','node_modules','archive') and not link(Path(folder)/d))
        for name in sorted(files):
            p=Path(folder)/name
            if name.startswith(('.','~$')) or link(p) or not p.is_file():
                continue
            rel=p.relative_to(root)
            if len(rel.parts)==2 and rel.parts[0] in DIRS and name.startswith('H1-index-'):
                continue
            category=next((g for g,ext in GROUPS.items() if p.suffix.lower() in ext.split()),None)
            if not category:
                continue
            if rel.parts[0] in DIRS:
                category=rel.parts[0]
            records.append(dict(path=rel.as_posix(),group=category,size=p.stat().st_size,sha256=digest(p)))
    return records

def index(root):
    root=root.resolve()
    records=scan(root)
    version=digest_bytes(records)
    for name in DIRS|{'.harness','.harness/registry','.harness/runs'}:
        p=root/name
        if p.exists() and (link(p) or not p.is_dir()):
            raise ValueError(f'目录冲突 {p}')
    for name in sorted(DIRS|{'.harness/registry','.harness/runs'}):
        (root/name).mkdir(parents=True,exist_ok=True)
    target=root/'.harness/registry'/version
    if target.exists():
        if json.loads((target/'catalog.json').read_text('utf8'))!=records:
            raise ValueError('索引版本冲突')
        return version
    for group in sorted(DIRS):
        rows=[r for r in records if r['group']==group]
        if not rows:
            continue
        stem=root/group/('H1-index-'+version)
        for ext,body in [('.json',json.dumps(rows,ensure_ascii=False,indent=2)),
                         ('.md','# 文件查询目录（相对项目根目录）\n\n'+'\n'.join('- '+r['path'] for r in rows))]:
            p=stem.with_suffix(ext)
            if p.exists() and not link(p) and p.read_text('utf8')==body:
                continue
            with p.open('x',encoding='utf8') as f:
                f.write(body)
    target.mkdir()
    save(target/'catalog.json',records)
    return version

def digest_bytes(records):
    import hashlib
    return hashlib.sha256(json.dumps(records,sort_keys=True).encode()).hexdigest()[:16]

def pack(root,version,selected,task):
    root=root.resolve()
    if len(version)!=16 or not all(c in '0123456789abcdef' for c in version):
        raise ValueError('invalid version')
    folder=root/'.harness/registry'/version
    if not folder.resolve().is_relative_to(root):
        raise ValueError('outside project')
    rows=json.loads((folder/'catalog.json').read_text('utf8'))
    if digest_bytes(rows)!=version:
        raise ValueError('索引已变更')
    items={r['path']:r for r in rows}
    picked=[]
    for rel in dict.fromkeys(selected):
        p=(root/rel).resolve()
        if not p.is_relative_to(root) or rel not in items or digest(p)!=items[rel]['sha256']:
            raise ValueError('文件不在当前版本或已变更，请重新登记')
        picked.append(items[rel])
    if not picked or not task.strip():
        raise ValueError('需要任务与输入')
    dest=root/'.harness/runs'/uuid.uuid4().hex
    if not dest.resolve().is_relative_to(root):
        raise ValueError('outside project')
    (dest/'data').mkdir(parents=True)
    for r in picked:
        out=dest/'data'/r['path']
        out.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root/r['path'],out)
        if digest(out)!=r['sha256']:
            raise ValueError('复制期间输入已变更')
    (dest/'TASK.md').write_text(task,'utf8')
    save(dest/'task.json',{'submission':{'outputs':standard_outputs()}})
    save(dest/'source.json',dict(version=version,inputs=picked))
    return dest

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('action',choices=['scan','index','pack'])
    cli.add_argument('root',type=Path)
    cli.add_argument('--version')
    cli.add_argument('--files',nargs='+')
    cli.add_argument('--task')
    a=cli.parse_args()
    if a.action=='scan':
        print(json.dumps(scan(a.root),ensure_ascii=False,indent=2))
    elif a.action=='index':
        print(index(a.root))
    else:
        if not all([a.version,a.files,a.task]):
            cli.error('pack requires --version --files --task')
        print(pack(a.root,a.version,a.files,a.task))
