"""Append-only review decisions for current Course8 runs and offline score snapshots."""
from pathlib import Path
import json,time
from modules_runner import read,sha,tasks
from course8_grading import ENGINES
import menu_ui as ui



def checked(folder,root):
    if not folder.resolve().is_relative_to(root.resolve()) or folder.is_symlink():
        raise ValueError('复核路径异常')
    return folder

def effective(home,k,op):
    b=read(op)
    if b.get('version') not in ENGINES or b.get('status')!='review':return b
    if b.get('task_id')!=k:raise ValueError('题号与成绩不符')
    records=checked(op.parent/'reviews'/k,op.parent)
    for p in sorted(records.glob('*.json'),reverse=True):
        row=read(checked(p,records))
        if row['score_sha256']!=sha(op):continue
        resolved=ENGINES[b['version']].resolve(b,home/k/'output',row['action'],row['reason'])
        if resolved!=row['resolved']:raise ValueError('复核快照与当前结果不符')
        return resolved
    return b

def record(home,k,op,expected,action,reason):
    checked(op,home)
    if sha(op)!=expected:raise ValueError('原成绩已变化')
    b=read(op)
    if b.get('task_id')!=k:raise ValueError('题号不符')
    if b.get('version') not in ENGINES:raise ValueError('复核版本不支持')
    resolved=ENGINES[b['version']].resolve(b,checked(home/k/'output',home),action,reason)
    dest=checked(op.parent/'reviews'/k,op.parent)
    dest.mkdir(exist_ok=True,parents=True)
    stamp=time.time_ns()
    fn=dest/f'{stamp}.json'
    payload=dict(task=k,score_sha256=expected,action=action,reason=reason,created_ns=stamp,resolved=resolved)
    temp=fn.with_suffix('.tmp')
    with temp.open('x',encoding='utf8') as f:json.dump(payload,f,ensure_ascii=False,allow_nan=False,indent=2)
    temp.rename(fn)
    return fn

def menu(home,batch):
    from course8_resume import report
    choices=sorted((p for p in (home/'offline').glob('*') if p.name.isdigit() and (p/'summary.json').is_file()),reverse=True)
    ui.section('成绩来源')
    print('  0  当前成绩')
    for i,p in enumerate(choices,1):
        rows=read(p/'summary.json').get('rows',[])
        versions=sorted({r['version'] for r in rows if r.get('version')})
        print(f'  {i}  {p.name}',','.join(versions))
    s=input('选择 > ').strip()
    if not s:return
    if not s.isdigit() or int(s)>len(choices):raise ValueError('来源无效')
    dest=home if int(s)==0 else checked(choices[int(s)-1],home)
    while True:
        rows=report(home,batch,save=False,snapshot=dest)
        available={r['id'] for r in rows if r.get('provisional_pct') is not None and r['eligible']}
        if not available:
            print('无可复核答卷')
            return
        k=input('输入待核题号，回车结束 > ').strip().upper()
        if not k:return
        if k not in available or k not in tasks:raise ValueError('题号不在可复核范围')
        op=home/k/'objective.json' if dest==home else dest/(k+'.json')
        digest=sha(op)
        b=read(op)
        ui.section(k+'  ·  '+ui.ids(b['pending']))
        print('答卷',home/k/'output')
        print('明细',op)
        print('上限前后',ui.number(b.get('before_cap')),'→',ui.number(b['subtotal']))
        for field in b['process'].get('disagree',[]):
            values=b['process']['results'][field]
            print(field,'提交',values['reported'],'复算',values['rebuilt'])
        extra='   2 撤销上限扣分' if b['process']['caps'] else ''
        action=input('1 采纳试算'+extra+'   回车暂缓 > ').strip()
        if not action:return
        if action not in ('1','2'):raise ValueError('决定无效')
        note=input('复核依据 > ').strip()
        from course8_versions import writing
        with writing(home):
            if read(home/'batch.json')!=batch:raise ValueError('批次状态已变化')
            fn=record(home,k,op,digest,'accept' if action=='1' else 'waive',note)
            print('已保存',fn)
            report(home,batch,save=True,snapshot=None if dest==home else dest)
