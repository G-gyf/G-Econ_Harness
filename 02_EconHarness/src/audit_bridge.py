"""Transfer only selected columns from a guarded trial to the trusted audit code."""
import ast
import inspect
import json
import time
import auto_audit
import data_tools
import frame_audit
from project import digest

def audit_frame(kind,actual,reference=None,**options):
    """Capture the declared frames only during controller-managed execution."""
    import json
    from pathlib import Path
    folder=Path('tmp')/'frame_checks'
    if not folder.is_dir():
        return
    idx=getattr(audit_frame,'_count',0)
    if idx>=8:
        (folder/'limit').touch()
        return
    audit_frame._count=idx+1
    spec=dict(kind=kind,options=options)
    try:
        keys=options.get('keys',[])
        common=keys+[options[k] for k in ('year','security','entity') if k in options]
        if kind=='tails':
            common+=options['columns']
        used=common+[options[k] for k in ('cutoff','result','previous') if k in options]
        raw=common+[options[k] for k in ('released','value') if k in options]+options.get('by',[])
        if reference is None and kind=='prediction':
            used.append(options['released'])
        def write(frame,cols,suffix):
            if not cols or not frame.columns.is_unique:
                raise ValueError('invalid audit columns')
            frame[list(dict.fromkeys(cols))].to_csv(folder/f'{idx}-{suffix}.csv',index=False)
        write(actual,used,'used')
        if isinstance(reference,str):
            spec['source']=reference
        elif reference is not None:
            write(reference,raw,'ref')
            spec['frame']=True
        text=json.dumps(spec,ensure_ascii=False,allow_nan=False)
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
        text=json.dumps(dict(kind=str(kind),invalid=True))
    (folder/f'{idx}.json').write_text(text,'utf8')

def prepare(trial,code):
    if 'audit_frame' not in code:
        return code
    tree=ast.parse(code)
    if not any(isinstance(node,ast.Call) and getattr(node.func,'id',None)=='audit_frame'
               for node in ast.walk(tree)):
        return code
    (trial/'tmp'/'frame_checks').mkdir(parents=True)
    # patch_code and restore_code reuse the previously embedded portable function.
    if any(isinstance(n,ast.FunctionDef) and n.name=='audit_frame' for n in tree.body):
        return code
    pos=0
    for node in tree.body:
        if (isinstance(node,ast.ImportFrom) and node.module=='__future__') or (
                isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant) and isinstance(node.value.value,str)):
            pos=node.end_lineno
        else:
            break
    lines=code.splitlines(keepends=True)
    lines.insert(pos,'\n'+inspect.getsource(audit_frame)+'\n')
    return ''.join(lines)

def collect(root,trial,state,left):
    folder=trial/'tmp'/'frame_checks'
    if not folder.is_dir():
        return []
    import pandas as pd
    records=[]
    def warn(reason):
        records.append(auto_audit.record(state,'frame',dict(level='WARN',reason=reason)))
    if folder.resolve()!=trial.resolve()/'tmp'/'frame_checks':
        warn('无效的核验目录')
        return records
    start=time.monotonic()
    remaining=64*1024*1024
    def verify(path,limit):
        nonlocal remaining
        if path.is_symlink() or not path.is_file() or path.resolve().parent!=folder.resolve():
            raise ValueError('核验文件不可读取')
        size=path.stat().st_size
        if size>min(limit,remaining):
            raise ValueError('核验文件超出读取预算')
        remaining-=size
        return path
    def table(path):
        p=verify(path,remaining)
        return pd.read_csv(p,dtype='string',keep_default_na=False,na_values=[''],compression=None)
    for i in range(8):
        path=folder/f'{i}.json'
        if not path.exists():
            break
        if left()<1 or time.monotonic()-start>12:
            warn('剩余时间不足，未完成所有行级核验')
            break
        try:
            spec=json.loads(verify(path,8192).read_text('utf8'))
            if not isinstance(spec,dict) or spec.get('invalid') or spec.get('kind') not in frame_audit.CHECKS:
                raise ValueError('核验类型、列或选项无效')
            kind=spec['kind']
            details=dict(origin='reported_frames',options=spec['options'])
            used=folder/f'{i}-used.csv'
            actual=table(used)
            details['used_sha256']=digest(used)
            ref=None
            if 'source' in spec:
                name=spec['source']
                manifest=json.loads((root/'inputs.json').read_text('utf8'))
                if isinstance(name,str) and name.startswith('data/') and name not in manifest:
                    name=name[5:]
                if not isinstance(name,str) or name not in manifest:
                    raise ValueError('参考文件未在输入清单中')
                source=data_tools.source(root,name)
                if source.stat().st_size>remaining:
                    raise ValueError('参考文件超出读取预算')
                remaining-=source.stat().st_size
                if digest(source)!=data_tools.expected_hash(root,name,manifest):
                    raise ValueError('输入文件已更改')
                ref,_=data_tools.frame(root,name)
                details.update(origin='input_reference',file=name,reference_sha256=data_tools.expected_hash(root,name,manifest))
            elif spec.get('frame'):
                path=folder/f'{i}-ref.csv'
                ref=table(path)
                details['reference_sha256']=digest(path)
            result=frame_audit.check(kind,actual,ref,**spec['options'])
            records.append(auto_audit.record(state,kind,result,**details))
        except (ValueError,TypeError,KeyError,OSError,IndexError,RecursionError) as exc:
            warn('核验未完成 '+str(exc)[:120])
    if not records or (folder/'limit').exists():
        warn('核验调用未执行或超过每轮八项上限')
    return records

def attach(root,trial,state,checks,left,restoring):
    """A failed data check cannot be cleared by silence or a generic reason."""
    events=collect(root,trial,state,left)
    checks.extend(events)
    failed={e['check'] for e in events if e['result']['level']=='FAIL'}
    passed={e['check'] for e in events if e['result']['level']=='PASS'}
    pending=set(state.get('pending_frame_checks',[]))
    if not restoring:
        for key in sorted(pending-passed-failed):
            checks.append(auto_audit.record(state,key,dict(level='FAIL',
                reason='前轮行级矛盾未复核，请修正后保留该项核验，或恢复已验收候选。')))
            failed.add(key)
    state['pending_frame_checks']=sorted(failed)
    state['lineage'][-1]['frame_coverage']=sorted(passed)
