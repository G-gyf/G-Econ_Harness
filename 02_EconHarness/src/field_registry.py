"""Run-local field bindings. Only the controller reads labels and commits mappings."""
import ast
import csv
import itertools
import json
import re
from pathlib import Path

import data_tools as dt
import pipeline
import quality
from project import digest


def _header(path, sheet, encoding):
    if path.suffix.lower() == '.xlsx':
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            ws = book.worksheets[sheet] if type(sheet) is int else book[sheet]
            rows = list(ws.iter_rows(max_row=3, values_only=True))
        finally:
            book.close()
    else:
        if sheet != 0 or path.suffix.lower() not in ('.csv', '.tsv'):
            raise ValueError('expected XLSX/CSV/TSV and valid sheet')
        with path.open(encoding=encoding, newline='') as stream:
            rows = list(itertools.islice(csv.reader(
                stream, delimiter='\t' if path.suffix.lower()=='.tsv' else ','), 3))
    return [[str(v).strip() if v is not None else '' for v in row] for row in rows]


def _forms(label):
    return {re.sub(r'\s+', '', x).casefold() for x in quality.label_forms(label)}


class Registry:
    def __init__(self, root, state, notes):
        self.root, self.state, self.notes = root, state, notes
        self.headers = {}
        self.sheet_names = {}
        self.inputs = json.loads((root/'inputs.json').read_text('utf8'))
        self.active = state.setdefault('field_registry', {})
        self.events = state.setdefault('field_audit', [])
        # Resume pre-1.8.3 named registrations without merging conflicting records.
        for key,row in list(self.active.items()):
            if isinstance(row.get('sheet'),str):
                index=self._sheet(row['file'],row['sheet'])
                new=json.dumps([row['file'],index,row['code']],ensure_ascii=False)
                normalized=dict(row,sheet=index)
                if new in self.active and self.active[new]!=normalized:
                    raise ValueError('同一工作表存在冲突登记，请复核 '+row['file'])
                self.active[new]=normalized
                del self.active[key]

    def _sheet(self,file,sheet):
        if type(sheet) not in (int,str) or (type(sheet) is int and sheet<0):
            raise ValueError('工作表须用实际页名或非负序号')
        if Path(file).suffix.lower()!='.xlsx':
            if sheet!=0:
                raise ValueError('文本表无工作表')
            return 0
        if file not in self.sheet_names:
            from openpyxl import load_workbook
            path=dt.source(self.root,file)
            if digest(path)!=self.inputs.get(file):
                raise ValueError('输入版本已变化 '+file)
            book=load_workbook(path,read_only=True,data_only=True)
            try:
                self.sheet_names[file]=[ws.title for ws in book.worksheets]
            finally:
                book.close()
        names=self.sheet_names[file]
        if isinstance(sheet,str) and sheet in names:
            return names.index(sheet)
        if type(sheet) is int and sheet<len(names):
            return sheet
        raise ValueError(f'工作表不存在 {file} {sheet!r}')

    def _table(self, file, sheet=0, encoding='utf-8-sig'):
        path = dt.source(self.root, file)
        file = path.relative_to((self.root/'data').resolve()).as_posix()
        sheet = self._sheet(file,sheet)
        key = (file, sheet, encoding)
        note = Path(file).with_suffix('.txt').as_posix()
        fields = self.notes.get(note, {})
        for name in [file] + ([note] if fields else []):
            if digest(dt.source(self.root, name)) != self.inputs.get(name):
                raise ValueError('输入版本已变化，请重新建立字段映射 '+name)
        if key not in self.headers:
            rows = _header(path, sheet, encoding)
            if not rows:
                raise ValueError('empty table')
            codes = rows[0]
            labels = {k:v['label'] for k,v in fields.items() if k in codes}
            # Only recognize a second header when independently anchored.
            extra = dict(zip(codes, rows[1])) if len(rows)>1 else {}
            matched = sum(bool(v) and labels.get(k)==v for k,v in extra.items())
            units = dict(zip(codes, rows[2])) if len(rows)>2 else {}
            multi = matched >= 2 or ('没有单位' in units.values() and
                    any(re.search('[一-龥]', v) for v in extra.values()))
            if not multi:
                extra, units = {}, {}
            for code,label in extra.items():
                if label:
                    labels.setdefault(code,label)
            self.headers[key] = (file, codes, labels, extra, units, self.inputs[file],
                                 self.inputs.get(note))
        return self.headers[key]

    def verify(self, file, bindings, sheet=0, encoding='utf-8-sig'):
        """核验同表字段。file, bindings=[{"code":"列名","concept":"目标经济含义"}]，可附 unit、reason(同义依据)、scope(时间/报表口径)，可选 sheet,encoding。"""
        if not isinstance(bindings,list) or not bindings:
            raise ValueError('bindings must be a nonempty list')
        file, codes, labels, extra, units, sha, note_sha = self._table(file,sheet,encoding)
        sheet = self._sheet(file,sheet)
        pending = {}
        for item in bindings:
            if not isinstance(item,dict) or not all(isinstance(item.get(k,''),str)
                    for k in ('code','concept','unit','reason','scope')):
                raise ValueError('bindings must contain string fields')
            code, concept = item['code'], item['concept'].strip()
            if not concept or not isinstance(code,str):
                raise ValueError('code and concept required')
            label = labels.get(code) or extra.get(code) or code
            matches = [k for k,v in labels.items() if _forms(concept) & _forms(v)]
            reason = item.get('reason','').strip()
            unit = units.get(code,'')
            problem = None
            if codes.count(code)!=1:
                problem = '缺列或列名重复'
            elif extra.get(code) and extra[code]!=label:
                problem = '字典与表头冲突 '+extra[code]
            elif item.get('unit') and unit and item['unit']!=unit:
                problem = '原始单位冲突 '+unit
            elif matches and code not in matches:
                problem = '目标对应其他字段'
            elif not (_forms(concept) & _forms(label)) or len(matches)>1:
                if not reason:
                    problem = '语义待核，需附 reason 及依据'
            row = dict(file=file, sheet=sheet, code=code, concept=concept, label=label,
                       unit=unit, expected_unit=item.get('unit'), scope=item.get('scope'),
                       source_hash=sha, dictionary_hash=note_sha, reason=reason,
                       status='conflict' if problem else
                       'model_explained' if reason else 'matched' if code in labels else 'header_only')
            key = json.dumps([file,sheet,code],ensure_ascii=False)
            if problem:
                self.events.append(dict(round=self.state['rounds'],row=row,error=problem))
                raise ValueError(f'{file} {code}={label}，目标 {concept}，{problem}，候选 {matches[:5]}')
            if key in pending and pending[key]!=row:
                raise ValueError('一次提交含冲突映射 '+code)
            pending[key] = row
        for key,row in pending.items():
            if self.active.get(key)!=row:
                self.events.append(dict(round=self.state['rounds'],row=row))
                self.active[key]=row
        return dict(sheet=sheet,fields=[(r['code'],r['label'],r['status'],r['unit']) for r in pending.values()])

    def _require(self, file, tokens, sheet=0, *, direct=False):
        if file.startswith(('data/','data\\')):
            file=file[5:]
        file=Path(file).as_posix()
        note = Path(file).with_suffix('.txt').as_posix()
        fields = self.notes.get(note,{})
        missing = []
        used=tokens.intersection(fields)
        if not direct:
            used={c for c in used if re.fullmatch(r'[a-zA-Z_]\w*\d\w*',c)}
        if not used:
            return
        sheet=self._sheet(file,sheet)
        for name in (file,note):
            if digest(dt.source(self.root,name))!=self.inputs.get(name):
                raise ValueError('字段来源已变化 '+name)
        for code in sorted(used):
            row = self.active.get(json.dumps([file,sheet,code],ensure_ascii=False))
            if not row or row['source_hash']!=self.inputs.get(file) or row['dictionary_hash']!=self.inputs.get(note):
                missing.append([code,fields[code]['label']])
        if missing:
            raise ValueError(f'先调用 verify_fields 核对 {file} sheet={sheet} 仅补缺少字段 {missing[:10]}')

    def _code_sheets(self,tree,file):
        """Resolve explicit pandas reads. Never infer a different page from a field name."""
        sheets=set()
        for call in ast.walk(tree):
            if not isinstance(call,ast.Call) or getattr(call.func,'attr',getattr(call.func,'id',''))!='read_excel':
                continue
            kw={x.arg:x.value for x in call.keywords}
            arg=call.args[0] if call.args else kw.get('io')
            if arg is None or not any(isinstance(v,ast.Constant) and isinstance(v.value,str)
                    and Path(v.value).name==Path(file).name for v in ast.walk(arg)):
                continue
            page=call.args[1] if len(call.args)>1 else kw.get('sheet_name',ast.Constant(0))
            try:
                value=ast.literal_eval(page)
            except (ValueError,TypeError):
                value=None
            if value is None:
                self._sheet(file,0)
                if len(self.sheet_names[file])!=1:
                    raise ValueError('多页取数请显式指定工作表名称或序号 '+file)
                value=0
            for item in value if isinstance(value,list) else [value]:
                sheets.add(self._sheet(file,item))
        return sorted(sheets) or [0]

    def before_code(self, code):
        if not self.notes:
            return
        try:
            tree = ast.parse(code)
        except (ValueError,SyntaxError,RecursionError):
            return
        # Detect preferred field + expected label even when the helper ignores its lookup.
        for call in ast.walk(tree):
            if not isinstance(call,ast.Call) or len(call.args)<2:
                continue
            arg, hints = call.args[-2:]
            if not isinstance(arg,ast.Constant) or not isinstance(arg.value,str):
                continue
            if not isinstance(hints,(ast.List,ast.Tuple)) or len(hints.elts)!=1:
                continue
            hint=hints.elts[0]
            if not isinstance(hint,ast.Constant) or not isinstance(hint.value,str):
                continue
            for note,fields in self.notes.items():
                if arg.value not in fields or Path(note).name not in ast.unparse(call):
                    continue
                actual=fields[arg.value]['label']
                targets=[k for k,v in fields.items() if v['label']==hint.value]
                if targets and actual!=hint.value:
                    raise ValueError(f'字段选择冲突 {note} {arg.value}={actual}，目标 {hint.value}，候选 {targets[:5]}')
        # Restrict preflight to possible column uses. A code printed in a
        # report or mentioned in a comment does not establish a data read.
        tokens=set()
        direct=set()
        for node in ast.walk(tree):
            if isinstance(node,ast.Subscript):
                direct.update(x.value for x in ast.walk(node.slice)
                              if isinstance(x,ast.Constant) and isinstance(x.value,str))
            elif isinstance(node,ast.Attribute):
                tokens.add(node.attr)
            elif isinstance(node,ast.Call) and not (
                    isinstance(node.func,ast.Attribute) and node.func.attr in ('write','write_text')):
                tokens.update(x.value for x in (*node.args,*(kw.value for kw in node.keywords))
                              if isinstance(x,ast.Constant) and isinstance(x.value,str))
            elif isinstance(node,(ast.List,ast.Tuple,ast.Set,ast.Dict,ast.Assign)):
                values = node.keys if isinstance(node,ast.Dict) else (
                    [node.value] if isinstance(node,ast.Assign) else node.elts)
                tokens.update(x.value for x in values if isinstance(x,ast.Constant) and isinstance(x.value,str))
        for file in self.inputs:
            if Path(file).suffix.lower() not in ('.csv','.xlsx'):
                continue
            if Path(file).name in code or len(self.notes)==1:
                pages=self._code_sheets(tree,file) if file.lower().endswith('.xlsx') else [0]
                for page in pages:
                    self._require(file,direct,page,direct=True)
                    self._require(file,tokens,page)

    def before_tool(self, tool, args):
        if not self.notes or tool in ('verify_fields','load_dataset','headers','fields','sample','profile'):
            return
        tokens=set(re.findall(r'\w+',json.dumps(args,ensure_ascii=False)))
        tables=pipeline.registry(self.root)
        def visit(name):
            rec=tables[name]
            if rec['operation']=='load_dataset':
                p=rec['parameters']
                f=dt.source(self.root,p['file']).relative_to((self.root/'data').resolve()).as_posix()
                self._require(f,tokens,p.get('sheet',0),direct=True)
            for parent in rec['parents']:
                visit(parent)
        for k in ('source','left','right','reference'):
            if isinstance(args.get(k),str) and args[k] in tables:
                visit(args[k])
        if isinstance(args.get('file'),str):
            self._require(args['file'],tokens,args.get('sheet',0),direct=True)

    def check_output(self, out):
        path=out/'answer.json'
        if not path.is_file() or not self.notes:
            return
        obj=json.loads(path.read_text('utf-8-sig'))
        if not isinstance(obj,dict) or not isinstance(obj.get('sources'),list):
            return
        for src in obj['sources']:
            if isinstance(src,dict) and isinstance(src.get('fields'),list) and isinstance(src.get('file'),str):
                self._require(src['file'],set(src['fields']),src.get('sheet',0),direct=True)
