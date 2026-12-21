"""DEV03 frozen comparison. Refresh is strictly offline, including when called directly."""
import csv
import hashlib
import io
import json
import statistics
import tempfile
from pathlib import Path

import compact
from run import p, root, get, digest, grade_output

REPORT = p/'reports'/'DEV03_alignment'
DSH = p/'reports'/'compact'/'DeepSeek'
ECON = DSH.parent/'EconHarness'
BATCH = 'align_v5'
IDS = ('Q57','Q58','Q59','Q60','Q61','Q64')
ALL = tuple(f'Q{i:02}' for i in range(1,101))
COMMON = tuple(q for q in ALL if q not in IDS)
SOURCES = (DSH/'all_third', ECON/'validation_v4', ECON/'validation_v5')
LABEL = {'auto_ok':'通过', 'issues':'有误', 'no_answer':'未交答案', 'invalid':'无效',
         'stopped':'中断', 'ready':'待测', 'running':'运行中'}


def require(condition, message):
    if not condition:
        raise ValueError('统一对比校验失败，'+message)


def baseline(home, plan):
    lock=plan['sources'][home.name]
    require(digest(home/'batch.json')==lock['batch_sha256'],home.name+' 批次配置已变')
    h=hashlib.sha256()
    records={}
    for q in ALL:
        data=(home/(q+'.json')).read_bytes()
        h.update(hashlib.sha256(data).digest())
        row=json.loads(data)
        require(row['id']==q and row['status'] in LABEL,home.name+' '+q+' 记录不完整')
        records[q]=row
    require(h.hexdigest()==lock['records_sha256'],home.name+' 原始记录已变，请重新核对版本')
    return records


def check_row(q, row, plan):
    require(row['id']==q and row['status'] in LABEL,q+' 题号或状态不符')
    if row['status'] in ('running','ready'):
        return
    require(row.get('budget')==plan['budget'] and 'started' in row and 'seconds' in row,
            q+' 缺少真实执行记录或预算不符')
    for field in ('model','effort'):
        if row.get(field):
            require(row[field]==plan[field],q+' '+field+' 与原实验不同')
    require(row.get('execution') in ('completed','timeout','failed','interrupted'),q+' 执行状态未确定')
    stopped=row['execution']!='completed' or row.get('late') or row['seconds']>row['budget']
    require(row['status']==('stopped' if stopped else row.get('grade')),q+' 评分和执行状态不符')


def collect(ids=IDS, timeout=1200):
    from headless import PROMPT
    plan=get(REPORT/'plan.json')
    require(plan['batch']==BATCH and tuple(plan['replace'])==IDS and set(ids)<=set(IDS),
            'align_v5 仅允许 57-61,64')
    require(timeout==plan['budget'] and compact.version()==plan['target'],'预算或题库版本不同')
    for name,value in plan['files'].items():
        require(digest(p/name)==value,name+' 与冻结版本不同')
    original,v4,v5=(baseline(home,plan) for home in SOURCES)
    require(get(SOURCES[0]/'batch.json')['prompt']==PROMPT,'DSH 公共指令已变')
    home=DSH/BATCH
    meta=home/'batch.json'
    if meta.exists():
        require(get(meta)==dict(tool='DeepSeek',version=plan['target'],prompt=PROMPT,
                                data=plan['files']['hashes.json']),'补测元数据不匹配')
    recorded={f.stem for f in home.glob('Q*.json') if f.stem[1:].isdigit()}
    require(recorded<=set(IDS) and (not recorded or meta.exists()),'补测批次混入其他题或缺少批次信息')
    aligned=original.copy()
    for q in IDS:
        # Never fall back to an older pass, including while the replacement is pending.
        row=dict(id=q,status='ready')
        if q in recorded:
            row=get(home/(q+'.json'))
            check_row(q,row,plan)
            folder=root/'exports'/'Compact'/'DeepSeek'/BATCH/q
            compact.check(q,folder)
            if row['status'] in ('auto_ok','issues'):
                result=grade_output(q,folder/'output')
                grade='issues' if any(result[k] for k in ('wrong','format','missing')) else 'auto_ok'
                require(grade==row['status'],q+' 现有交付与评分记录不一致')
        aligned[q]=row
    return plan, original, v4, v5, aligned


def totals(table, ids):
    values=[table[q] for q in ids]
    if any(x['status'] in ('ready','running') for x in values):
        return None
    times=[x['seconds'] for x in values]
    tokens=[x.get('totalTokens') for x in values]
    return [sum(x['status']=='auto_ok' for x in values),sum(x['status']=='stopped' for x in values),
            round(sum(times)/3600,2),round(statistics.median(times),1),
            sum(tokens) if all(type(t) is int for t in tokens) else '用量不全']


def write_report(path, text, encoding='utf8'):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,mode='w',encoding=encoding,newline='') as temp:
        temp.write(text)
    try:
        Path(temp.name).replace(path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def refresh():
    plan,orig,v4,v5,aligned=collect()
    home=ECON/'validation_v6'
    v71=baseline(home,plan)
    require(get(home/'batch.json')['version']==plan['target'],'V7.1 题库版本不一致')
    for q,row in v71.items():
        check_row(q,row,plan)
    pending=[q for q in IDS if aligned[q]['status'] in ('ready','running')]
    unknown=[q for q in IDS if q not in pending and not (aligned[q].get('model') and aligned[q].get('effort'))]
    progress=f'DSH 已记录 {len(IDS)-len(pending)}/6 道补测'
    if pending:
        progress+='，待完成 '+ '、'.join(pending)
    lines=['# DEV03 同题对比','',progress+'。','',
           '当前题库 '+plan['target'][:8]+'。DSH 采用 all_third 中的 94 道同版题及 align_v5 中固定的 6 道新题。V5 使用 validation_v5 全批，V7.1 使用 validation_v6 全批。V4 仅参与同版 94 题比较。','',
           '| 范围 | 系统 | 自动通过 | 中断 | 总时长（小时） | 耗时中位数（秒） | 总 Token |',
           '|---|---|---:|---:|---:|---:|---:|']
    for ids,tables in [(ALL,[('DSH',aligned),('V5',v5),('V7.1',v71)]),
                       (COMMON,[('DSH',orig),('V4',v4),('V5',v5),('V7.1',v71)])]:
        for name,table in tables:
            stats=totals(table,ids)
            fields=[f'{stats[0]}/{len(ids)}',*stats[1:]] if stats else ['待补齐']+['—']*4
            lines.append('| '+' | '.join(map(str,['新版 100 题' if ids==ALL else '同版 94 题',name,*fields]))+' |')
    if unknown:
        lines+=['','以下补测缺少模型名或推理强度记录，配置一致性待核实。'+'、'.join(unknown)]
    lines+=['','## 补测明细','','| 题号 | DSH 原记录 | DSH 新记录 | V5 |','|---|---|---|---|']
    for q in IDS:
        lines.append('| '+' | '.join([q]+[LABEL[t[q]['status']] for t in (orig,aligned,v5)])+' |')
    lines+=['','## 计分说明','',
            '- 补测固定替换六题，旧题即使已通过也不回填。中断和超时计入分母，未完结的记录暂不发布全量成绩。',
            '- 保留 DSH Q49 超时、V4 Q01 连接失败、V5 Q99 协议失败、V7.1 Q100 统计表精度错误。V7.1 的 Q97 和 Q98 采用中断归档后的补测结果。诊断性重跑与作废批次不计入。',
            '- all_third 有 12 题曾经重跑，详见逐题表。时长与用量只统计选入的记录，缺失时不按零补齐。自动通过仅代表评分器检查通过。',
            '- 原始批次独立保存。逐题表为 comparison.csv，冻结清单为 plan.json。','']
    buf=io.StringIO(newline='')
    w=csv.writer(buf)
    w.writerow(['题号','研究需求','同版94题','DSH选用批次','DSH原结果','DSH统一结果','DSH执行状态','DSH秒','DSH总Token',
                'V4同版结果','V4秒','V4总Token','V5结果','V5秒','V5总Token','DSH原批曾重跑','补测模型','补测推理强度','V7.1结果','V7.1秒','V7.1总Token'])
    for q in ALL:
        old=q in COMMON
        a=aligned[q]
        def cells(row):
            return [LABEL[row['status']],row.get('seconds',''),row.get('totalTokens','')]
        w.writerow([q,compact.public(q)['research']['question'],'是' if old else '否',
                    'all_third' if old else BATCH,LABEL[orig[q]['status']],LABEL[a['status']],a.get('execution',''),
                    *cells(a)[1:],*(cells(v4[q]) if old else ['题面不同','','']),*cells(v5[q]),
                    '是' if q in plan['prior_retries'] else '否',a.get('model','') if not old else '',
                    a.get('effort','') if not old else '',*cells(v71[q])])
    write_report(REPORT/'comparison.csv',buf.getvalue(),'utf-8-sig')
    write_report(REPORT/'summary.md','\n'.join(lines))
    print(progress,flush=True)
    print('统一成绩', REPORT/'summary.md',flush=True)
    if not pending:
        print('100 题自动通过数    DSH',totals(aligned,ALL)[0],'   V5',totals(v5,ALL)[0],'   V7.1',totals(v71,ALL)[0])


if __name__=='__main__':
    refresh()
