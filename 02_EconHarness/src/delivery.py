"""Shared checks for the public task specification. No reference answers."""
import json
from pathlib import PurePosixPath


def standard_outputs():
    return dict(answer='output/answer.json', evidence='output/evidence.md',
                analysis=['output/analysis.py'])


def normalize(submission):
    """Accept legacy file lists without rewriting the original task."""
    if not isinstance(submission, dict):
        raise ValueError('submission 应为对象')
    outputs = submission.get('outputs', {})
    if isinstance(outputs, list):
        base = standard_outputs()
        known = {base['answer'], base['evidence'], *base['analysis']}
        if any(not isinstance(name, str) for name in outputs):
            raise ValueError('交付清单中需要文件名')
        extras = [name for name in outputs if name not in known]
        if extras:
            base['files'] = extras
        outputs = base
    if not isinstance(outputs, dict):
        raise ValueError('outputs 应为对象或文件名列表')
    return dict(submission, outputs=outputs)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('答案字段重复 '+key)
        result[key] = value
    return result


def _matches(value, spec):
    kind = spec.get('type')
    if 'enum' in spec and value not in spec['enum']:
        return False
    if kind == 'array':
        if not isinstance(value, list) or not all(_matches(v, spec.get('items', {})) for v in value):
            return False
        if len(value)<spec.get('minItems',0) or len(value)>spec.get('maxItems',len(value)):
            return False
        return not spec.get('uniqueItems') or len(set(json.dumps(v, sort_keys=True) for v in value)) == len(value)
    if kind=='object' or (kind is None and 'properties' in spec):
        if not isinstance(value,dict) or set(spec.get('required',[]))-value.keys():
            return False
        props=spec.get('properties',{})
        if spec.get('additionalProperties') is False and value.keys()-props.keys():
            return False
        return all(_matches(value[k],props[k]) for k in value.keys() & props.keys())
    if kind == 'string':
        return isinstance(value, str) and len(value.strip()) >= max(1, spec.get('minLength', 1))
    types = {'integer': (int,), 'number': (int, float), 'boolean': (bool,), 'object': (dict,)}
    return kind is None or type(value) in types.get(kind, ())


def _artifact(out, name):
    if not isinstance(name, str) or '\\' in name or ':' in name:
        raise ValueError('交付文件路径无效')
    path = PurePosixPath(name)
    if len(path.parts) < 2 or path.parts[0] != 'output' or '..' in path.parts:
        raise ValueError('交付路径须位于 output 内 '+name)
    target = out.joinpath(*path.parts[1:])
    if not target.resolve().is_relative_to(out.resolve()) or not target.is_file() or not target.stat().st_size:
        raise ValueError('缺少或为空 '+name)
    return target


def inspect(out, submission):
    """Validate the supported answer schema and explicitly requested artifacts."""
    outputs = normalize(submission)['outputs']
    defaults = standard_outputs()
    for key in ('answer','evidence'):
        if outputs.get(key, defaults[key]) != defaults[key]:
            raise ValueError('当前执行器需要 '+defaults[key])
        _artifact(out, defaults[key])
    analysis = outputs.get('analysis', defaults['analysis'])
    if isinstance(analysis, str):
        analysis = [analysis]
    if not isinstance(analysis, list) or 'output/analysis.py' not in analysis:
        raise ValueError('当前执行器仅支持 output/analysis.py')
    _artifact(out, 'output/analysis.py')
    if not (out/'evidence.md').read_text('utf-8-sig').strip():
        raise ValueError('缺少依据')
    answer = json.loads((out/'answer.json').read_text('utf-8-sig'), object_pairs_hook=_unique)
    json.dumps(answer, allow_nan=False)
    if not isinstance(answer, dict) or not answer:
        raise ValueError('答案必须为非空对象')
    schema = submission.get('schema', {})
    properties = schema.get('properties', {})
    missing = set(schema.get('required', [])) - answer.keys()
    extra = answer.keys() - properties.keys()
    issues = []
    if missing:
        issues.append('缺少字段 '+str(sorted(missing)))
    if schema.get('additionalProperties') is False and extra:
        issues.append('多余字段 '+str(sorted(extra)))
    for key in sorted(answer.keys() & properties.keys()):
        if not _matches(answer[key], properties[key]):
            issues.append('字段类型或取值不符 '+key)
    for group in ('tables', 'figure', 'files'):
        names = outputs.get(group, [])
        for name in names if isinstance(names, list) else [names]:
            try:
                target = _artifact(out, name)
                if target.suffix.lower() == '.png':
                    with target.open('rb') as stream:
                        if stream.read(8) != b'\x89PNG\r\n\x1a\n':
                            issues.append('PNG 文件头无效 '+name)
            except ValueError as exc:
                issues.append(str(exc))
    if issues:
        raise ValueError('，'.join(issues[:5]))
    if submission.get('public_checks'):
        import task_contract
        task_contract.check_public(answer,out,submission['public_checks'])
    return answer
