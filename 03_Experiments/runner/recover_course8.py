from pathlib import Path
import headless,json,sys
def recover(root,dest):
    dest.mkdir(exist_ok=True,parents=True)
    seen=set()
    for f in sorted(root.glob('T??/run.json')):
        r=json.loads(f.read_text(encoding='utf8'))
        headless.trace(f.parent,dest,r,recover=True)
        assert r['trace']=='complete' and r['session'] not in seen and 'estimatedCnyPeak' in r,r.get('trace_reason')
        seen.add(r['session'])
        print(r['id'],r['totalTokens'],r['estimatedCnyPeak'],flush=True)
if __name__=='__main__':recover(Path(sys.argv[1]),Path(sys.argv[2]))
