"""Course8 batch resume. Archive network-failed or interrupted tasks, then continue the batch.

Reset rules mirror econ_resume: archive to attempts/<id>/<NNN>, never delete.
Only network-failed, interrupted, leftover-running, and failed/error tasks with no
answer.json are reset; completed tasks keep their records and are skipped.
This file is not part of the frozen batch fingerprints; do not add it to hashes().
"""
from pathlib import Path
import hashlib,json,re,time
import modules_runner as m

RESULTS=m.RESULTS

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def put(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),'utf8')

def home_of(agent,name):
    home=RESULTS/agent/name
    if not home.is_dir():raise ValueError('未找到批次 '+agent+'/'+name)
    return home

def frozen(home):
    batch=json.loads((home/'batch.json').read_text('utf-8-sig'))
    cur=m.hashes()
    if cur!=batch['hashes']:
        diff=[k for k in set(batch['hashes'])|set(cur) if batch['hashes'].get(k)!=cur.get(k)]
        raise ValueError('题库或运行代码已变化，禁止续跑: '+','.join(sorted(diff)))
    return batch

def reason(k,rec,d):
    if rec.get('failure_type')=='network':return 'network'
    ex=rec.get('execution')
    if ex in ('interrupted','running'):return ex
    if ex in ('failed','error') and not (d/'output'/'answer.json').is_file():
        return ex+'_no_answer'
    return None

def status(agent,name):
    home=home_of(agent,name)
    batch=frozen(home)
    plan={'skip':[],'reset':[],'run':[],'blocked':[]}
    for k in batch['ids']:
        d=home/k
        rp=d/'run.json'
        if not d.is_dir() or not rp.is_file():
            plan['run'].append(k);continue
        rec=json.loads(rp.read_text('utf-8-sig'))
        if rec.get('execution')=='completed':
            plan['skip'].append(k);continue
        why=reason(k,rec,d)
        (plan['reset'] if why else plan['blocked']).append((k,why) if why else (k,rec.get('execution')))
    return home,batch,plan

def archive(home,k,why):
    d=home/k
    rec=json.loads((d/'run.json').read_text('utf-8-sig'))
    if rec.get('id')!=k:raise ValueError('题号与运行记录不符 '+k)
    parent=home/'attempts'/k
    parent.mkdir(parents=True,exist_ok=True)
    dest=parent/f"{1+max((int(x.name) for x in parent.iterdir() if x.name.isdigit()),default=0):03}"
    d.rename(dest)
    put(dest/'attempt.json',dict(reason=why,id=k,run_sha256=sha(dest/'run.json'),archived_at=time.time()))
    return dest

def reset(agent,name):
    home,batch,plan=status(agent,name)
    if plan['blocked']:
        raise ValueError('存在不可自动重置的题目，请人工核查: '+str(plan['blocked']))
    for k,why in plan['reset']:
        dest=archive(home,k,why)
        print(k,'已归档到',dest,'原因',why,flush=True)
    return home,batch,plan

def resume(agent,name):
    home,batch,plan=reset(agent,name)
    todo=[k for k in batch['ids'] if not (home/k/'run.json').is_file()]
    print(agent,name,'跳过',','.join(plan['skip']) or '无','；待运行',','.join(todo) or '无',flush=True)
    if not todo:
        print('批次已完成。');return
    import headless,workbuddy,econ
    args={'DeepSeek':lambda:headless.preflight('DeepSeek'),'WorkBuddy':workbuddy.preflight,'EconHarness':econ.preflight}[agent]()
    print('每题 2400 秒，独立临时目录，非系统级沙箱。续跑将从首题开始计费。')
    if input('确认数据授权及模型费用，输入 RUN 启动 > ').strip()!='RUN':return
    frozen=batch['hashes']
    for k in todo:
        if m.hashes()!=frozen:raise ValueError('批内版本已变化')
        if m.run_one(k,home,agent,args)['execution']!='completed':break

if __name__=='__main__':
    try:
        agent={'1':'DeepSeek','2':'WorkBuddy','3':'EconHarness'}[input('1 DSH   2 WorkBuddy   3 Econ_harness > ').strip()]
        name=input('批次名 [pilot_2] > ').strip() or 'pilot_2'
        if not re.fullmatch('[a-zA-Z0-9_-]{1,60}',name):raise ValueError('批次名无效')
        action=input('1 重置网络失败题并续跑   2 仅重置归档   3 查看状态 > ').strip()
        if action=='3':
            _,_,plan=status(agent,name)
            print('跳过(已完成):',','.join(plan['skip']) or '无')
            print('将重置:',','.join(k for k,_ in plan['reset']) or '无')
            print('将运行:',','.join(plan['run']) or '无')
            print('需人工核查:',plan['blocked'] or '无')
        elif action=='2':
            reset(agent,name)
        elif action=='1':
            resume(agent,name)
        else:raise ValueError('操作无效')
    except (OSError,KeyError,RuntimeError,ValueError) as exc:
        print('未完成，请检查批次名和网络。',exc)
    except KeyboardInterrupt:
        print('已中断。')
