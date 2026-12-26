import sys,tempfile,shutil,contextlib,io
from pathlib import Path
import headless as h
from unittest.mock import patch

with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()),patch.multiple(h,root=h.root,p=h.p):
    root=Path(t)
    h.root=root
    shutil.copyfile(h.p/'hashes.json',root/'hashes.json')
    h.p=root
    sample=root/'dummy.py'
    sample.write_text("""from pathlib import Path
import sys
assert Path('TASK.md').exists() and 'TASK.md' in sys.argv[1]
Path('output/answer.json').write_text('{}')
print('done')
""",'utf8')
    for tool in ('DeepSeek',):
        cmd=[sys.executable,str(sample)]
        ids=h.select('38,55,100')
        h.run(tool,'test',ids,'prepare')
        h.run(tool,'test',ids,'run',cmd)
        reports=root/'reports/compact'/tool/'test'
        assert all(h.get(reports/(k+'.artifacts.json'))['answer']>=0 for k in ids)
        assert all(h.get(reports/(k+'.json'))['status']=='issues' for k in ids)
        h.run(tool,'test',ids,'run',cmd)
        h.run(tool,'test',ids,'grade')
        h.run(tool,'error',ids,'run',[sys.executable,'-c','raise SystemExit(2)'])
        assert h.get(reports.parent/'error/Q38.json')['status']=='stopped'
        assert h.get(reports.parent/'error/Q55.json')['execution']=='failed'
        sample.write_text("from pathlib import Path;import time;Path('output/answer.json').write_text('{}');time.sleep(5 if Path.cwd().name=='Q38' else 0)",'utf8')
        h.run(tool,'timeout',ids[:2],'run',cmd,timeout=1.5)
        d=reports.parent/'timeout'
        for action in ('run','grade'):
            h.run(tool,'timeout',ids[:2],action,cmd)
            a=h.get(d/'Q38.json')
            assert a['execution']=='timeout' and a['grade']=='issues' and a['status']=='stopped'
            assert h.get(d/'Q55.json')['execution']=='completed' 
print('OK: isolated folders, submission, resume, grade, failure continuation, timeout, partial grading')
