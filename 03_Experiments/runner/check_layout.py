import run, alignment, econ, compact, launcher
from run import get,digest,p,root
print(len(run.tasks),len(alignment.collect()[-1]))
home=p/'reports/compact/EconHarness/pilot_v73'
meta=get(home/'batch.json')
files=[econ.Path(econ.__file__),p/'run.py',p/'compact.py',p/'usage_cost.py',p/'batch.py',p/'econ_resume.py',*econ.app.glob('*.py')]
assert meta['code']=={f.name:digest(f) for f in files}
assert meta['data']==digest(p/'hashes.json') and meta['version']==compact.version()
for path in (root/'exports/Compact/EconHarness/pilot_v73').iterdir():
 compact.check(path.name,path)
print('signatures and packs OK')
