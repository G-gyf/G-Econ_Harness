"""Freeze only requirements visible to the agent, before any candidate exists."""
import csv
import re


def compile_public(text,task=None):
    rules = {}
    task=task or {}
    schema=task.get('submission',{}).get('schema',{})
    public_id=task.get('task_id')
    heading=re.search(r'^\s*#\s+([A-Za-z][A-Za-z0-9_-]*\d+)(?=\s|$)',text)
    if 'task_id' in schema.get('required',[]) or '"task_id"' in text:
        if isinstance(public_id,str) and public_id:
            rules['task_id']=public_id
        elif heading:
            rules['task_id']=heading[1]
    if 'type=outliers' in text and 'raw 表示原值' in text:
        rules['raw_method']='raw'
    if 'ROA 记 roa' in text and 'end 表示期末资产分母' in text and 'average 表示' in text:
        rules['roa_codes']=['end','average']
    if 'artifacts 填证据文件名数组' in text:
        rules['artifact_list']=True
    result = re.search(r'results\[0\]\s*(?:按题意顺序使用|字段为)\s*([\w, ]+)', text)
    if result:
        rules['scalars'] = [s.strip() for s in result[1].split(',') if s.strip()]
    method = re.search(r'模型代码\s+([\w-]+)', text)
    if method:
        rules['estimator'] = method[1]
    columns = re.search(r'([\w.-]+\.csv)[，,]?\s*列为?\s*([A-Za-z_]\w*(?:,\s*[A-Za-z_]\w*)+)', text)
    if columns:
        rules['table'] = columns[1]
        rules['columns'] = [c.strip() for c in columns[2].split(',')]
        for other,fields in re.findall(r'([\w.-]+\.csv)[，,]?\s*列为?\s*([A-Za-z_]\w*(?:,\s*[A-Za-z_]\w*)+)',text):
            if other!=rules['table']:
                rules.setdefault('other_tables',{})[other]=[v.strip() for v in fields.split(',')]
    if 'samples[0].n' in text and ('明细行数' in text or '数据行数' in text):
        rules['count_rows'] = True
    if 'results[0]' in text and '提交结果对象' in text:
        rules['named_results'] = True
    for name,fields in re.findall(r'(results|samples|models)\[0\]\s*含\s*([^。\n]+)',text):
        names=re.findall(r'(?:^|、)\s*([A-Za-z_]\w*)',re.sub('（[^）]*）','',fields))
        if names:
            rules.setdefault('required_fields',{})[name]=names
    return rules


def first(answer, name):
    items = answer.get(name)
    if not isinstance(items,list) or not items or not isinstance(items[0],dict):
        raise ValueError(name+'[0] 必须是具名对象，不能按位置猜字段。请从具名计算结果重新导出。')
    return items[0]


def check_declarations(answer,out,rules):
    if 'task_id' in rules and answer.get('task_id')!=rules['task_id']:
        raise ValueError('task_id 与当前任务 '+rules['task_id']+' 不同。先核对任务内容、程序和明细，禁止仅替换编号掩盖串题。')
    if rules.get('artifact_list'):
        from delivery import _artifact
        items=answer.get('artifacts')
        if not isinstance(items,list) or not items or not all(isinstance(x,str) for x in items):
            raise ValueError('artifacts 应为非空文件名数组')
        for item in items:
            _artifact(out,item if item.startswith('output/') else 'output/'+item)
    if rules.get('raw_method'):
        ops=answer.get('operations',[])
        if not isinstance(ops,list):
            raise ValueError('operations 应为数组')
        for i,op in enumerate(ops):
            if not isinstance(op,dict):
                raise ValueError(f'operations[{i}] 应为对象')
            if op.get('type')!='outliers':
                continue
            method=op.get('method')
            if not isinstance(method,str) or method.strip().lower() in ('','none','null','no','false','unprocessed','未处理','原值'):
                raise ValueError(f'operations[{i}].method 请核对实际处理。原值填 raw 或省略此操作，其他方法按实填写。')
            cols=op.get('columns')
            if not isinstance(cols,list) or not all(isinstance(x,str) and x.strip() for x in cols):
                raise ValueError(f'operations[{i}].columns 应为交付列名数组')
            if method in ('linear01','year_linear01','order01','order005') and not cols:
                raise ValueError(f'operations[{i}].columns 缺少实际处理列')
    if rules.get('roa_codes'):
        variables=answer.get('variables',[])
        if not isinstance(variables,list):
            raise ValueError('variables 应为数组')
        for i,v in enumerate(variables):
            if not isinstance(v,dict):
                raise ValueError(f'variables[{i}] 应为对象')
            if v.get('name') not in ('roa','pre_roa'):
                continue
            label=v.get('definition')
            if not isinstance(label,str) or not label.strip():
                raise ValueError(f'variables[{i}].definition 缺少定义')
            if label in rules['roa_codes']:
                continue
            # Fully stated ratios can stand on their own. Do not infer a code
            # for generic descriptions such as "assets from the same year".
            if (re.search(r'净利润\s*(?:除以|/|÷)\s*(?:当年末|期末|年末)(?:总资产|资产总计)(?:[，。；、,\s]|$)',label)
                    and not re.search('平均|average|或|待核|不确定',label)):
                continue
            if (re.search(r'\b(?:end|average)\b',label,re.I) or
                ('净利润' in label and re.search('资产总计|总资产',label)
                 and re.search('期末|年末|同年|平均',label))) and not (
                    label.startswith('其他口径') or v.get('alternative_reason')):
                raise ValueError(f'variables[{i}].definition 核对实际分母后填 end 或 average，说明另放 detail。'
                                 '其他口径如实保留，可用 alternative_reason 说明差异，不自动猜测。')


def check_public(answer, out, rules):
    check_declarations(answer,out,rules)
    for name,fields in rules.get('required_fields',{}).items():
        missing=set(fields)-first(answer,name).keys()
        if missing:
            raise ValueError(f'{name}[0] 缺字段 {sorted(missing)}')
        if any(first(answer,name)[k] is None for k in fields):
            raise ValueError(f'{name}[0] 必填字段不能为 null')
    if rules.get('named_results') or rules.get('scalars'):
        result = first(answer,'results')
        absent = [key for key in rules.get('scalars',[]) if key not in result]
        if absent:
            raise ValueError('results[0] 缺字段 '+str(absent))
        for key in rules.get('scalars',[]):
            if type(result[key]) not in (int,float,bool):
                raise ValueError('results[0].'+key+' 应为数值或布尔标量')
    if rules.get('estimator') and first(answer,'models').get('estimator')!=rules['estimator']:
        raise ValueError('models[0].estimator 应按公开要求填写 '+rules['estimator'])
    if rules.get('count_rows'):
        n=first(answer,'samples').get('n')
        if type(n) is not int or n<0:
            raise ValueError('samples[0].n 应为非负整数')
    if rules.get('table'):
        from delivery import _artifact
        for name,cols in rules.get('other_tables',{}).items():
            check_public(answer,out,dict(table=name,columns=cols))
        path=_artifact(out,'output/'+rules['table'])
        with path.open(encoding='utf-8-sig',newline='') as stream:
            rows=csv.reader(stream,strict=True)
            header=next(rows,[])
            if header!=rules['columns']:
                raise ValueError(path.name+' 列名及顺序应为 '+str(rules['columns']))
            count=0
            raw=set()
            if rules.get('raw_method'):
                for op in answer.get('operations',[]):
                    if op.get('type')=='outliers' and op.get('method')=='raw':
                        raw.update(op['columns'] or header)
            paired=[(header.index('before_'+k),header.index(k)) for k in raw
                    if k in header and 'before_'+k in header]
            for row in rows:
                if not row:
                    continue
                count+=1
                if len(row)!=len(header):
                    raise ValueError(f'{path.name} 数据行 {count} 列数异常')
                for left,right in paired:
                    if row[left]!=row[right]:
                        import math
                        if not math.isclose(float(row[left]),float(row[right]),rel_tol=1e-12,abs_tol=1e-15):
                            raise ValueError(f'{path.name} 第 {count} 行 {header[right]} 与 raw 声明矛盾')
        if rules.get('count_rows') and n!=count:
            raise ValueError(f'samples[0].n={n} 与 {path.name} 实际 {count} 行不符')
        if rules.get('count_rows') and 'n' in rules.get('required_fields',{}).get('results',[]):
            if first(answer,'results')['n']!=n:
                raise ValueError('results[0].n 与 samples[0].n 不一致')


def definition_hints(text,answer):
    """Keep alternate definitions legal. Never derive a code from prose automatically."""
    hints=[]
    variables=answer.get('variables')
    for item in variables if isinstance(variables,list) else []:
        if not isinstance(item,dict):
            continue
        name=item.get('name')
        if not isinstance(name,str) or not re.fullmatch(r'\w+',name):
            continue
        label=item.get('definition')
        if isinstance(label,str) and len(label)>12 and re.search(
                r'\b'+re.escape(name)+r'\b.{0,12}(?:定义代码|[，、]\s*[a-z_]+\s*(?:表示|、))',text):
            hints.append(name+' 若采用题面已定义口径，definition 仅填对应代码，解释写入证据。替代口径保留原意。')
    return hints[:4]
