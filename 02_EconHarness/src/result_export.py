"""Portable optional exporter for tasks with named results and tabular evidence."""
import ast
import inspect
import re

_PUBLIC_TASK_ID=None


def _split_declared_codes(out=None,assets=()):
    """Separate an explicit public definition code from its explanation, never infer a ratio."""
    import re,json,sys
    from pathlib import Path
    def unique(pairs):
        d=dict(pairs)
        if len(d)!=len(pairs):
            raise ValueError('duplicate key')
        return d
    args=sys.argv[1:]
    dest=out or (args[args.index('--out')+1] if '--out' in args and args.index('--out')+1<len(args) else 'output')
    path=Path(dest)/'answer.json'
    if not path.is_file() or path.is_symlink():
        return
    try:
        obj=json.loads(path.read_text('utf-8-sig'),object_pairs_hook=unique)
    except ValueError:
        return
    if not isinstance(obj,dict) or not isinstance(obj.get('variables'),list):
        return
    changed=False
    for v in obj['variables']:
        if not isinstance(v,dict) or v.get('name') not in ('roa','pre_roa') or 'detail' in v:
            continue
        text=v.get('definition')
        if not isinstance(text,str) or v.get('alternative_reason'):
            continue
        label=re.match(r'^\s*(?:(?:定义代码\s*|code\s*=\s*)?(?:roa[_（(])?)(end|average)(?=[）)；;：（(:\s])',text,re.I)
        if not label or '净利润' not in text:
            continue
        code=label[1].lower()
        if (len(set(re.findall(r'end|average',text.lower())))!=1 or
            re.search('不确定|待核|未定|可能|不是|并非|或|二选一|改为|调整后|剔除|扣除|季度|中位数|期初',text)):
            continue
        if code=='end' and ('平均' in text or not re.search('年末|期末',text) or
                            not re.search('总资产|资产总计',text)):
            continue
        if code=='average' and ('平均' not in text or not (
                re.search('总资产|资产总计',text) or any(re.search(r'(?<![a-zA-Z0-9_])'+re.escape(field)+r'(?![a-zA-Z0-9_])',text)
                                              for field in assets))):
            continue
        v['definition'],v['detail']=code,text
        changed=True
    if changed:
        path.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2),encoding='utf-8')

def export_result(answer, results, evidence, tables, out='output'):
    """Serialize named results and their evidence from one computation."""
    from pathlib import Path
    import json,csv
    folder=Path(out)
    folder.mkdir(parents=True,exist_ok=True)
    if not isinstance(results,dict) or not results:
        raise ValueError('results must be a nonempty named mapping')
    if not isinstance(evidence,str) or not evidence.strip():
        raise ValueError('write the evidence and limitations')
    item=dict(answer)
    if 'results' in item and item['results']!=[results]:
        raise ValueError('conflicting results')
    item['results']=[results]
    if _PUBLIC_TASK_ID:
        if item.setdefault('task_id',_PUBLIC_TASK_ID)!=_PUBLIC_TASK_ID:
            raise ValueError('task_id mismatch, check the task and evidence before exporting')
    files=[]
    for name,rows in tables.items():
        if Path(name).name!=name or not name.endswith('.csv') or ':' in name or '\\' in name:
            raise ValueError('expected a CSV file name')
        target=folder/name
        if hasattr(rows,'to_csv'):
            rows.to_csv(target,index=False,encoding='utf-8')
        else:
            it=iter(rows)
            first=next(it,None)
            if not isinstance(first,dict) or not first:
                raise ValueError('use named rows, or a DataFrame with headers for an empty table')
            with target.open('w',encoding='utf-8',newline='') as fp:
                w=csv.DictWriter(fp,fieldnames=list(first))
                w.writeheader()
                w.writerow(first)
                for row in it:
                    if row.keys()!=first.keys():
                        raise ValueError('inconsistent CSV row keys')
                    w.writerow(row)
        files.append(name)
    item.setdefault('artifacts',['evidence.md',*files])
    (folder/'evidence.md').write_text(evidence,encoding='utf-8')
    (folder/'answer.json').write_text(json.dumps(item,ensure_ascii=False,allow_nan=False,indent=2),encoding='utf-8')


def asset_fields(notes):
    labels={}
    for table in notes.values():
        for field,info in table.items():
            labels.setdefault(field,set()).add(info.get('label'))
    return sorted(k for k,v in labels.items() if v and v<={'总资产','资产总计'} and re.fullmatch(r'[A-Za-z_]\w*',k))


def embed(code,rules,notes=None):
    """Insert only on explicit call, keeping future statements and portable replay."""
    if not rules.get('named_results'):
        return code
    if rules.get('roa_codes') and ('answer.json' in code or 'export_result' in code) and 'def _split_declared_codes(' not in code:
        fields=[k for k in asset_fields(notes or {}) if k in code]
        code+='\n\n'+inspect.getsource(_split_declared_codes)+f'\n_split_declared_codes(assets={fields!r})\n'
    if 'export_result' not in code:
        return code
    tree=ast.parse(code)
    if any(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name=='export_result' for n in ast.walk(tree)):
        return code
    if not any(isinstance(n,ast.Call) and getattr(n.func,'id',None)=='export_result' for n in ast.walk(tree)):
        return code
    lines=code.splitlines(keepends=True)
    pos=0
    for node in tree.body:
        if (isinstance(node,ast.ImportFrom) and node.module=='__future__') or (
                isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant) and isinstance(node.value.value,str)):
            pos=node.end_lineno
        else:
            break
    lines.insert(pos,'\n_PUBLIC_TASK_ID='+repr(rules.get('task_id'))+'\n'+inspect.getsource(export_result)+'\n')
    return ''.join(lines)
