"""Local source notes and conservative checks on submitted claims."""
import re
import json
import ast


def field_literals(code):
    """Collect likely references, ignoring comments and embedded prose."""
    try:
        tree = ast.parse(code)
    except (ValueError, SyntaxError, RecursionError):
        return set()
    tokens = {node.value for node in ast.walk(tree)
              if isinstance(node, ast.Constant) and isinstance(node.value, str)
              and node.value.isidentifier()}
    tokens.update(node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute))
    return tokens


def label_forms(label):
    # Keep the authoritative label in the response even for a shortened match.
    forms={label,label.replace('产生的','')}
    forms.update(item.replace('现金流量','现金流') for item in list(forms))
    if len(label)>=4 and label.endswith(('合计','总计')):
        forms.add('总'+label[:-2])
    return forms


def definition_checks(notes, task, code, evidence):
    """Offer alternatives from local dictionaries. These are advisory only."""
    refs = field_literals(code)
    alternatives = []
    problems = []
    for file, fields in notes.items():
        used = {k: v['label'] for k, v in fields.items() if k in refs}
        if not used:
            continue
        claims = evidence.translate(str.maketrans('', '', chr(96)+'*「“'))
        # A metadata row example is a cell value, not a field definition.
        claims = re.sub(r'(?:元数据|表头行|单位行)[（(](?:如|例如)[^()\n（）]*[）)]','',claims)
        labels = {v['label']:k for k,v in fields.items() if len(v['label']) >= 3}
        for key, label in used.items():
            token = r'(?<![A-Za-z_0-9])' + re.escape(key) + r'(?![A-Za-z_0-9])'
            # Parentheses after a formula often describe the *whole* formula.
            # Treat them as a label only for a single, exact dictionary name.
            # A / B: label A / label B is not a standalone claim about B.
            mapping = token + r'\s*(?:为|是|表示|代表|对应|[：:=＝])\s*([\u4e00-\u9fff]{3,32})(?![\u4e00-\u9fff])'
            after = [m[1] for m in re.finditer(mapping,claims)
                     if not (re.search(r'[\w]+\s*[/／、]\s*$',claims[:m.start()])
                             and re.match(r'\s*[/／、]',claims[m.end():]))]
            after += re.findall(token + r'\s*[（(]\s*([\u4e00-\u9fff]{3,32})\s*[）)]',claims)
            before = re.findall(r'([\u4e00-\u9fff]{3,32}?)(?:字段|代码|列名)\s*[：:=]?\s*' + token,claims)
            candidates = [name for name in after if name in labels]
            candidates += [max((name for name in labels if phrase.endswith(name)),key=len,default=None)
                           for phrase in before]
            for claimed in candidates:
                if claimed and claimed != label:
                    problems.append([file,key,label,claimed])
                    break
        for key, item in fields.items():
            label = item['label']
            if len(label) < 3 or key in refs or key in evidence:
                continue
            forms = label_forms(label)
            if any(f != label and f in task for f in forms) or any(p[0]==file and p[3]==label for p in problems):
                alternatives.append([file,key,label])
    if not problems and not alternatives:
        return {}
    return dict(dictionary_vs_evidence=problems[:4], possible_fields=alternatives[:5],
                instruction='逐项核对字典原名、取数表达式与证据。候选仅为文本线索，动态取列或自行构造时核实公式，不要仅因提示改值。')


def registry(root):
    notes = {}
    if (root/'references.json').is_file():
        from pathlib import Path
        import research_inputs as sources
        refs=sources.refs_for(root)
        for name,row in refs.items():
            if not name.lower().endswith('.txt'):continue
            stem=re.sub(r'\[DES\]\[xlsx\](?=\.txt$)','',name,flags=re.I)
            if not any(Path(stem).with_suffix(ext).as_posix() in refs for ext in ('.csv','.xlsx')):continue
            raw=sources.prefix(row,name,262144)
            fields={}
            for line in raw.decode('utf-8-sig',errors='replace').splitlines():
                match=re.match(r'^\s*(\w+)\s*\[([^\]]+)\]\s*[-—]\s*(.*)',line)
                if match:
                    code,label,definition=match.groups()
                    fields[code]=dict(label=label,definition=definition[:1200])
            if fields:notes[name]=fields
    for path in sorted((root/'data').rglob('*.txt')):
        if not any(path.with_suffix(ext).is_file() for ext in ('.xlsx', '.csv')):
            continue
        fields = {}
        with path.open(encoding='utf-8-sig', errors='replace') as stream:
            for line in stream:
                match = re.match(r'^\s*(\w+)\s*\[([^\]]+)\]\s*[-—]\s*(.*)', line)
                if match:
                    code, label, definition = match.groups()
                    fields[code] = dict(label=label, definition=definition[:1200])
        if fields:
            notes[path.relative_to(root/'data').as_posix()] = fields
    (root/'dictionary.json').write_text(json.dumps(notes,ensure_ascii=False),'utf8')
    return notes


def matches(notes,task):
    """Keep competing sources visible. No field selection or inferred values."""
    hits=[(file,code,item['label']) for file,fields in notes.items()
          for code,item in fields.items() if len(item['label'])>=2
          and any(form in task for form in label_forms(item['label']) if len(form)>=2)]
    return sorted(hits,key=lambda x:(x[2] not in task,-len(x[2])))[:10]


def hints(notes):
    out = {}
    for file, fields in notes.items():
        for key, item in fields.items():
            if len(re.findall(r'\w+\s*[＝=]',item['definition'])) >= 2:
                out.setdefault(key+' '+item['definition'][:110], []).append(file)
    return list(out)[:8]


def inspect(out):
    answer = out/'answer.json'
    evidence = out/'evidence.md'
    if not answer.exists() or not evidence.exists():
        return [], []
    try:
        obj=json.loads(answer.read_text('utf-8-sig'))
        text=evidence.read_text('utf-8-sig').replace('**','').replace(chr(96),'')
    except (ValueError,OSError):
        return [], []
    warnings, errors = [], []
    if not isinstance(obj,dict):
        return [], []
    for key,value in obj.items():
        if type(value) is not bool or not re.fullmatch(r'\w+',key):
            continue
        pattern=r'(?im)^\s*(?:[-*]\s*)?(?:[^。\n]{0,60}[（(])?'+re.escape(key)+r'[）)]?\s*[:：=]\s*(true|false)\b'
        for claim in re.findall(pattern,text):
            if claim.lower()!=str(value).lower():
                errors.append(f'{key}: answer={value}, evidence={claim}. 请核对筛选口径和原始字段。')
    if zero_sample(text):
        warnings.append('证据含零样本，请核对数据字典、筛选值及日期范围。')
    return warnings, errors


def zero_sample(text):
    """Separate counts of exceptions from the size of an analysis sample."""
    for clause in re.split(r'[，。；、,;\n]',text):
        for hit in re.finditer(r'(?:样本量|行数|观测数|样本数)\s*[:：=为]\s*0(?![\d.])',clause):
            prefix=clause[:hit.start()]
            before=prefix.rstrip()
            if re.search(r'(?:重复(?:键|记录)?|缺失|空白|无效|异常|不合格|未匹配|剔除|排除|删除|丢弃|错误)'
                         r'(?:的|有效|样本|记录|数据|\s)*$',before):
                continue
            if not before or before!=prefix or re.search(r'(?:[：:*#\-]|筛选后|有效|剩余|最终|样本|合并后|匹配后|处理后)$',before):
                return True
    return False
