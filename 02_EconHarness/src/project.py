from pathlib import Path
import json, hashlib, shutil, uuid, time

def replace_snapshot(temp, dest):
    """On Windows a reader can briefly prevent replacing its open file."""
    for delay in (.01,.02,.04,.08,.16):
        try:
            return temp.replace(dest)
        except PermissionError as exc:
            if getattr(exc,'winerror',None) not in (5,32):raise
            time.sleep(delay)
    return temp.replace(dest)

def save(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), 'utf8')

def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(1048576), b''):
            h.update(block)
    return h.hexdigest()

def catalog(folder):
    return {p.relative_to(folder).as_posix(): digest(p)
            for p in sorted(folder.rglob('*')) if p.is_file()}

def init(root):
    root.mkdir(parents=True, exist_ok=False)
    for name in 'data_raw data_intermediate data_analysis metadata code results literature word notes archive .harness/runs'.split():
        (root/name).mkdir(parents=True)
    save(root/'project.json', {'version':1, 'name':root.name})
    (root/'notes/decisions.md').write_text('# 研究决策记录\n','utf8')

def prepare(src, base):
    for name in ('TASK.md','task.json','data'):
        if not (src/name).exists():
            raise ValueError('缺少 '+name)
    if base.resolve().is_relative_to((src/'data').resolve()):
        raise ValueError('运行目录不能位于输入数据内')
    root = base/uuid.uuid4().hex
    (root/'output').mkdir(parents=True)
    for name in ('TASK.md','task.json'):
        shutil.copyfile(src/name, root/name)
    shutil.copytree(src/'data', root/'data')
    save(root/'inputs.json',catalog(root/'data'))
    return root
