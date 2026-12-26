"""Deadline evidence for Course8. Preserve execution status separately from grading."""
from pathlib import Path
import hashlib
import json
import math
import time


def required(k, output):
    names = ['answer.json', 'analysis.py', 'requirements.txt', 'evidence.md']
    names += ['panel.csv','unmatched.csv'] if k=='T01' else ['evidence.csv']
    answer = json.loads((output/'answer.json').read_text('utf-8-sig'))
    if not isinstance(answer,dict) or answer.get('task_id')!=k or answer.get('status')!='completed':
        raise ValueError('答卷题号或状态无效')
    if (answer.get('entity_key') or {}).get('type')=='custom_id':
        names.append('entity_map.csv')
    return names


CHECK_DELIVERY = ('timeout', 'failed')


def start(record):
    record['receipt_required'] = True
    record['delivery_start'] = time.time()


def receipt(k, output, rec):
    output = Path(output)
    try:
        start_time = rec.get('delivery_start',rec.get('started'))
        budget = rec.get('budget')
        if any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 for x in (start_time,budget)):
            raise ValueError('缺少起始时间或时限')
        if output.is_symlink() or not output.is_dir() or output.resolve().parent!=output.parent.resolve():
            raise ValueError('交付目录无效')
        if any(p.is_symlink() or not p.resolve().is_relative_to(output.resolve()) for p in output.rglob('*')):
            raise ValueError('交付目录含外部链接')
        entries = {}
        for name in required(k,output):
            p=output/name
            first=p.stat()
            if not p.is_file() or not first.st_size:
                raise ValueError('缺件或空文件 '+name)
            digest=hashlib.sha256(p.read_bytes()).hexdigest()
            if first.st_mtime_ns!=p.stat().st_mtime_ns: raise ValueError('交付仍在变化')
            entries[name]=dict(seconds=first.st_mtime-start_time,sha256=digest)
        seconds=[v['seconds'] for v in entries.values()]
        on_time=min(seconds)>=0 and max(seconds)<=budget
        return dict(on_time=on_time, basis='output_mtime',started=start_time,budget=budget,
                    files=entries,last_seconds=max(seconds),reason='' if on_time else '交付时间超出预算')
    except (OSError,ValueError,TypeError,AttributeError) as exc:
        return dict(on_time=False,reason=str(exc) if isinstance(exc,ValueError) else '缺件或时间无法核实')


def assess(k, output, rec, score):
    state=rec.get('execution')
    if state not in CHECK_DELIVERY: return None
    proof=receipt(k,output,rec)
    reason=proof.get('reason')
    if rec.get('delivery_receipt') is not None and rec['delivery_receipt']!=proof:
        reason='交付与收卷记录不一致'
    historical_exit = state=='failed' and not rec.get('receipt_required') and 'delivery_receipt' not in rec
    if historical_exit:
        # v2.7.1 recorded receipts only for timeouts. Use the original DSH process clock.
        seconds=rec.get('seconds')
        if (rec.get('agent')!='DeepSeek' or rec.get('trace')!='complete'
                or not rec.get('started') or rec['started']!=rec.get('delivery_start',rec['started'])
                or type(seconds) not in (int,float) or not math.isfinite(seconds)
                or seconds<proof.get('last_seconds',0)):
            reason='无法核实历史交付时间或进程记录'
    elif (state=='failed' or rec.get('receipt_required') or rec.get('delivery_start') is not None) and not rec.get('delivery_receipt'):
        reason='缺少收卷记录'
    if state=='failed':
        code=rec.get('exit_code')
        if (type(code) is not int or code==0 or rec.get('failure_type') or rec.get('late')
                or rec.get('id')!=k or rec.get('agent') not in ('DeepSeek','WorkBuddy','EconHarness')):
            reason='非单纯进程异常退出'
    if rec.get('agent')=='WorkBuddy' and rec.get(state+'_audit_passed') is not True:
        reason='缺少 WorkBuddy 审计记录'
    if state=='failed' and (score.get('maximum')!=90 or type(score.get('subtotal')) not in (int,float)
            or not 0<=score['subtotal']<=90 or (score.get('pending') and score.get('status')=='draft')):
        reason='客观分无效或仍待核实'
    if (score.get('missing') or score.get('status') not in ('draft','review')
            or score.get('subtotal') is None or score.get('task_id')!=k or not score.get('process')
            or score['process'].get('error')):
        reason='未取得有效答卷'
    return dict(proof,accepted=bool(proof['on_time'] and not reason),reason=reason or '',
                source='live' if not historical_exit and 'delivery_start' in rec else 'historical')
