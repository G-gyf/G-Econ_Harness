import batch as b
import tempfile,sys,json,io,contextlib,csv
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
    t=Path(tmp)
    b.root=t;b.p=t/'private';b.p.mkdir()
    (b.p/'hashes.json').write_bytes((Path(__file__).resolve().parents[2]/'01_Benchmark/evaluator/dev03/hashes.json').read_bytes())
    mock=t/'mock.py'
    mock.write_text("""from pathlib import Path
import json
k=json.loads(Path('task.json').read_text())['id']
assert Path('START.txt').exists() and not Path('gold.json').exists()
Path('output/answer.json').write_text('{}')
Path('output/DONE.txt').write_text(k)
""",'utf8')
    b.command=lambda label:[sys.executable,str(mock)]
    ids=b.select('1-100')
    assert ids==b.select('all') and len(ids)==100
    b.batch('Mock','test',ids,poll=.03)
    home=b.p/'reports/batches/Mock/test'
    records=list(csv.DictReader((home/'summary.csv').open(encoding='utf-8-sig')))
    assert len(records)==100 and all(x['status']=='issues' for x in records)
    stamp=(home/'Q38.json').stat().st_mtime_ns
    b.batch('Mock','test',ids,poll=.03)
    assert (home/'Q38.json').stat().st_mtime_ns==stamp
    b.batch('Mock','test',ids,action='grade')
    b.command=lambda label:[sys.executable,'-c','pass']
    b.batch('Mock','pause',ids,timeout=.2,poll=.02)
    h=home.parent/'pause'
    r=b.get(h/'Q01.json')
    assert r['status']=='paused' and not (h/'Q02.json').exists()
    folder=Path(r['folder'])
    (folder/'output/answer.json').write_text('{}')
    (folder/'output/DONE.txt').write_text('Q01')
    b.batch('Mock','pause',['Q01'])
    assert b.get(h/'Q01.json')['status']=='issues'
print('100 mock submissions, resume, regrade, timeout, late delivery OK')
