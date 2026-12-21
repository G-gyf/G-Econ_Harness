import argparse, json, subprocess, os, sys, time, shutil
from project import Path, prepare, init, catalog, save, digest

def read(p):
    return json.loads(p.read_text('utf-8-sig'))

def check(folder):
    answer = read(folder/'answer.json')
    if not isinstance(answer,dict) or not answer:
        raise ValueError('答案必须为非空对象')
    if not (folder/'evidence.md').read_text('utf8').strip():
        raise ValueError('缺少依据')
    return answer

def run(src, base, agent, rounds=4, seconds=180):
    start = time.monotonic()
    root = prepare(src,base)
    state = {'status':'incomplete','model':getattr(agent,'model','offline'),'rounds':0}
    task = (root/'TASK.md').read_text('utf8')
    outputs = read(root/'task.json')['submission']['outputs']
    context = dict(task=task,files=list(read(root/'inputs.json')),outputs=outputs)
    def left():
        return seconds-(time.monotonic()-start)
    def log(event, **fields):
        with (root/'trace.jsonl').open('a',encoding='utf8') as stream:
            print(json.dumps(dict(event=event,remaining_s=round(left(),3),**fields)),file=stream)
    try:
        for i in range(rounds):
            if left()<=0:
                break
            state['rounds']=i+1
            log('request',step=i+1)
            try:
                code = agent(context,left())
                if not isinstance(code,str) or not code.strip():
                    raise ValueError('无有效程序')
                work = root/f'attempt-{i+1}'
                work.mkdir()
                shutil.copytree(root/'data',work/'data')
                out = work/'output'
                out.mkdir()
                script = out/'analysis.py'
                script.write_text(code,'utf8')
                context['previous_code']=code
                log('execute',sha256=digest(script))
                if left()<=0:
                    break
                proc = subprocess.run([sys.executable,'-X','utf8','output/analysis.py'],
                    cwd=work,timeout=min(60,left()),capture_output=True,
                    env={k:v for k,v in os.environ.items() if k.upper() in
                         ('TEMP','TMP','SYSTEMROOT','PATH','WINDIR','SYSTEMDRIVE')})
                log('exit',returncode=proc.returncode)
                if proc.returncode:
                    raise ValueError(proc.stderr.decode('utf8','replace')[-800:])
                check(out)
                if catalog(work/'data')!=read(root/'inputs.json'):
                    raise ValueError('输入被修改')
                if script.read_text('utf8')!=code.replace('\r\n','\n'):
                    raise ValueError('复算脚本被修改')
                shutil.copytree(out,root/'output',dirs_exist_ok=True)
                save(root/'artifacts.json',catalog(root/'output'))
                state['status']='format_checked'
                break
            except (ValueError,KeyError,OSError,subprocess.TimeoutExpired) as exc:
                context['feedback']=str(exc)[-900:]
                (root/f'error-{i+1}.txt').write_text(str(exc),'utf8')
                log('retry',error=type(exc).__name__)
    finally:
        state.update(elapsed_s=seconds-left(),usage=getattr(agent,'usage',[]))
        save(root/'state.json',state)
        log(state['status'])
    return root

DEMO="""import csv,json
from pathlib import Path
values=[float(r['x']) for r in csv.DictReader(open('data/sample.csv'))]
Path('output/answer.json').write_text(json.dumps({'mean':sum(values)/len(values)}),'utf8')
Path('output/evidence.md').write_text('sample.csv, x, arithmetic mean, n='+str(len(values)),'utf8')
"""

def demo(base):
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)
        (p/'data').mkdir()
        (p/'data/sample.csv').write_text('x\n2\n4\n6\n','utf8')
        (p/'TASK.md').write_text('计算 x 均值','utf8')
        save(p/'task.json',{'submission':{'outputs':{}}})
        return run(p,base,lambda c,t:DEMO)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['init','demo','inspect','run'])
    parser.add_argument('path',type=Path,nargs='?')
    parser.add_argument('--runs',type=Path,default=Path(__file__).parent/'runs')
    parser.add_argument('--allow-cloud-and-local-python',action='store_true')
    a=parser.parse_args()
    if a.action!='demo' and not a.path:
        parser.error('需要路径')
    if a.action=='init':
        init(a.path)
    elif a.action=='inspect':
        print(read(a.path/'task.json')['submission']['outputs'],len(catalog(a.path/'data')))
    else:
        if a.action=='demo':
            root=demo(a.runs)
        else:
            if not a.allow_cloud_and_local_python:
                parser.error('云端通信和本机代码执行未授权')
            from model import DeepSeek
            root=run(a.path,a.runs,DeepSeek())
        print(root,read(root/'state.json'))
        sys.exit(int(read(root/'state.json')['status']!='format_checked'))
