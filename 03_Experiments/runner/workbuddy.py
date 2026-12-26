"""WorkBuddy pilot. No IMA. This is not an OS sandbox."""
import re, hashlib, time, json, shutil, subprocess, tempfile
from pathlib import Path

MODEL='glm-5.3-flash'
EFFORT='high'
MAX_TURNS='60'
TIMEOUT=1200  # 与 DSH 单题预算一致，由 headless.run 传入

def preflight():
    cli=shutil.which('codebuddy.cmd')
    if not cli: raise ValueError('未找到 codebuddy.cmd')
    version=subprocess.check_output([cli,'--version'],timeout=30).decode().strip()
    print('WorkBuddy',version,'·',MODEL,'·',EFFORT,'·',MAX_TURNS,'轮')
    print('允许本地写入与 Shell，无系统沙箱，数据可能上传。')
    return cli,version

def parse_log(log):
    result=None;tool_calls=0;actual='';flags=set();names=[];bad=0
    for line in log.read_bytes().splitlines():
        try: event=json.loads(line)
        except ValueError: bad+=1; continue
        if not isinstance(event,dict): continue
        if event.get('type')=='assistant':
            for c in (event.get('message') or {}).get('content') or []:
                if isinstance(c,dict) and c.get('type')=='tool_use':
                    tool_calls+=1
                    name=c.get('name','')
                    names.append(name)
                    if name not in TOOLS: flags.add('tool:'+name)
                    command=str((c.get('input') or {}).get('command',''))
                    if NETWORK.search(command): flags.add('network_command')
        if event.get('type')=='system' and event.get('subtype')=='init':
            actual=str(event.get('model') or '')
            print('模型',actual,flush=True)
            if actual!=MODEL: flags.add('model_mismatch')
            if event.get('mcp_servers') or any(str(t).startswith('mcp__') for t in event.get('tools',[])):
                flags.add('external_mcp')
        if event.get('type')=='result': result=event
    if not actual: flags.add('missing_init')
    if bad: flags.add('invalid_stream')
    if result:
        if result.get('permission_denials'): flags.add('permission_denied')
        for model in result.get('modelUsage') or {}:
            if model not in (MODEL,'total'): flags.add('model_mismatch')
    return result,tool_calls,actual,dict(flags=sorted(flags),tools=names)

def save_usage(home,k,result,tool_calls,actual):
    total=((result.get('_meta') or {}).get('codebuddy.ai/sessionCost') or {}).get('total') or ((result.get('modelUsage') or {}).get('total') or {})
    usage={x:result.get(x) for x in ('usage','total_cost_usd','duration_ms','num_turns','permission_denials') if result.get(x) is not None}
    raw=usage.get('usage') or {}
    detail=(result.get('modelUsage') or {}).get(actual) or {}
    parts=[detail.get(x) for x in ('inputTokens','cacheReadInputTokens','cacheCreationInputTokens','outputTokens')]
    if all(type(x) is int for x in parts):
        usage.update(totalTokens=sum(parts),uncachedInputTokens=parts[0],tokenSource='modelUsage')
    elif type(raw.get('input_tokens')) is int and type(raw.get('output_tokens')) is int:
        usage.update(totalTokens=raw['input_tokens']+raw['output_tokens'],tokenSource='usage')
    usage.update(model=actual,effort=EFFORT,modelCalls=total.get('modelCalls'),credits=total.get('credits'),tool_calls=tool_calls)
    (home/(k+'.wb.result.json')).write_text(json.dumps(usage,ensure_ascii=False,indent=2),encoding='utf8')
    return usage

def recover_delivery(work,folder,k,record,audit,state):
    from course8_delivery import receipt
    output=work/'output'
    if audit['flags'] or not receipt(k,output,record)['on_time']:
        return False
    for rel,digest in record['inputs'].items():
        f=work/rel
        if (f.is_symlink() or not f.resolve().is_relative_to(work.resolve()) or not f.is_file()
                or hashlib.sha256(f.read_bytes()).hexdigest()!=digest):
            raise ValueError('WorkBuddy 输入已变化')
    shutil.copytree(output,folder/'output',dirs_exist_ok=True)
    record[state+'_audit_passed']=True
    record.update(model=MODEL,effort=EFFORT)
    return True


def execute(args,folder,home,k,timeout,prompt,*,delivery_record=None):
    cli,version=args
    log=home/(k+'.wb.jsonl')
    tools=','.join(TOOLS)
    cmd=[cli,'-p',prompt,'--strict-mcp-config','--no-session-persistence',
         '--setting-sources','user','--tools',tools,'--allowedTools',tools,
         '--disallowedTools','WebSearch,WebFetch,Agent,Skill,PowerShell,ComputerUse,LibraryUpload', '-y',  # 非交互预授权本地写入与 Shell；仅在独立临时目录运行，非系统沙箱
         '--model',MODEL,'--effort',EFFORT,
         '--max-turns',MAX_TURNS,'--output-format','stream-json','--verbose']
    print(k,'WorkBuddy 运行中',flush=True)
    with tempfile.TemporaryDirectory(prefix='wbexam_') as tmp:
        work=Path(tmp)/k
        shutil.copytree(folder,work)
        with log.open('xb') as out, log.with_suffix('.stderr').open('wb') as err:
            if delivery_record is not None:delivery_record['delivery_start']=time.time()
            proc=subprocess.Popen(cmd,cwd=work,stdout=out,stderr=err,stdin=subprocess.DEVNULL)
            try: rc=proc.wait(timeout)
            except (subprocess.TimeoutExpired,KeyboardInterrupt) as exc:
                subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],capture_output=True)
                proc.wait(10)
                if isinstance(exc,subprocess.TimeoutExpired) and delivery_record is not None:
                    out.flush()
                    _,_,_,audit=parse_log(log)
                    log.with_suffix('.audit.json').write_text(json.dumps(audit),encoding='utf8')
                    recover_delivery(work,folder,k,delivery_record,audit,'timeout')
                raise
        result,tool_calls,actual,audit=parse_log(log)
        log.with_suffix('.audit.json').write_text(json.dumps(audit),encoding='utf8')
        if result: save_usage(home,k,result,tool_calls,actual)
        if rc or not result or result.get('is_error') or result.get('subtype','success')!='success':
            msg=str((result or {}).get('result',''))+log.with_suffix('.stderr').read_text('utf8',errors='replace')
            if re.search(r'ECONNRESET|ETIMEDOUT|ENOTFOUND|EAI_AGAIN|fetch failed|connection reset|network error|HTTP (502|503|504)',msg,re.I):
                raise RuntimeError('WB_NETWORK')
            if (rc and delivery_record is not None
                    and not re.search(r'HTTP (401|402|403|404)|unauthorized|billing|insufficient (credits|balance)|quota exceeded',msg,re.I)
                    and recover_delivery(work,folder,k,delivery_record,audit,'failed')):
                return rc
            raise RuntimeError('WB 无有效结束事件，请查看 '+str(log))
        if audit['flags']: raise RuntimeError('WB_AUDIT '+str(audit['flags']))
        output=work/'output'
        if output.is_symlink() or any(p.is_symlink() for p in output.rglob('*')):
            raise RuntimeError('拒绝链接文件')
        shutil.copytree(output,folder/'output',dirs_exist_ok=True)
        if not (output/'answer.json').is_file(): raise RuntimeError('WB 未交卷，检查工具权限')
        return 0

TOOLS=('Read','Write','Edit','Glob','Grep','Bash')
NETWORK=re.compile(r'https?://|\b(curl|wget|Invoke-WebRequest|Invoke-RestMethod|requests\.|urllib\.request|socket\.connect|pip install|git clone)',re.I)

def config(version,timeout):
    return dict(model=MODEL,effort=EFFORT,maxTurns=int(MAX_TURNS),timeout=timeout,
                cli=version,adapter=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())

def archive(home,folder,k,r):
    target=home/'attempts'/k/str(time.time_ns())
    target.mkdir(parents=True)
    shutil.copy2(home/(k+'.json'),target)
    for path in home.glob(k+'.wb.*'):
        path.rename(target/path.name)
    out=folder/'output'
    if out.exists(): out.rename(target/'output')
    out.mkdir()
    print(k,'已归档异常，重新执行',target,flush=True)
    return dict(id=k,status='ready',folder=str(folder),retries=r.get('retries',0)+1)
