"""Read-only replay of recorded DSH sessions. Never launches the model."""
from headless import p,trace,get,save,summarize
from pathlib import Path
import re,sys
def replay(name):
    if not re.fullmatch('[a-zA-Z0-9_-]+',name):raise ValueError(name)
    src=p/'reports/compact/DeepSeek'/name
    out=p/'reports/trace_v2'/name
    files=[f for f in src.glob('Q*.json') if f.stem[1:].isdigit()]
    if not files:raise ValueError('No task records')
    out.mkdir(parents=True,exist_ok=True)
    for f in files:
        r=get(f)
        if 'started' not in r:continue
        old=r.get('calls')
        trace(Path(r['folder']),out,r)
        if r.get('trace')=='unavailable':raise RuntimeError((f.name,r['trace_error']))
        data=get(out/(f.stem+'.trace.json'))
        assert len(data['steps'])==r['calls'] and old in (None,r['calls'])
        assert r['tool_union_s']<=r.get('seconds',float('inf'))+.01
        save(out/f.name,r)
    summarize(out)
if __name__=='__main__':replay(sys.argv[1])
