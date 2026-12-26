"""One-time local, byte-verified archive. Extract only to a separate recovery tree."""
from pathlib import Path
import hashlib,json,zipfile,tempfile
out=Path(__file__).resolve().parent
project=out.parents[2]
results=project/'03_Experiments/results/Course8'
bench=project/'01_Benchmark/route_a/modules8'
runner=project/'03_Experiments/runner'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def key(p):return p.relative_to(project).as_posix()
def dump(p,data):p.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
def paths():
    for root in [bench,runner,results,project/'01_Benchmark/benchmark/DEV03/shared']:
        for p in root.rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:yield p
    yield project/'启动测评.cmd'
    yield project/'02_EconHarness/docs/harness_project_design_log.md'
    yield project/'项目导航.md'
if __name__=='__main__':
    items={}
    with zipfile.ZipFile(out/'before.zip','x',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for p in paths():
            assert not p.is_symlink()
            items[key(p)]=dict(sha=sha(p),mtime_ns=p.stat().st_mtime_ns)
            z.write(p,key(p))
    dump(out/'before.json',items)
    with zipfile.ZipFile(out/'before.zip') as z:
        assert len(z.namelist())==len(items)
        for k,v in items.items():
            assert hashlib.sha256(z.read(k)).hexdigest()==v['sha']==sha(project/k)
    print('PASS',len(items),sha(out/'before.zip'))
