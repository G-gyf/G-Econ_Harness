"""Course8 v2.7. Preserve the v2.6 result ceiling and 25/12 allocation."""
import json
import re
import shutil
import tempfile
from pathlib import Path
import judge26 as prior
import market27
import upstream27
from judge_v2 import load, rows

VERSION = 'course8-v2.7'
same = prior.same


def roa_alias(a):
    """Only recover a missing/generic enum from a unique positive declaration."""
    entries = [v for v in rows(a,'variables') if v.get('name') in ('roa','pre_roa')]
    if sum(v.get('name')=='roa' for v in entries)!=1: return None
    if any(not isinstance(v.get('definition',''),str) for v in entries): return None
    if all(v.get('definition') in ('end','average') for v in entries): return None
    found = set()
    for v in entries:
        text = ' '.join(str(v.get(c,'')) for c in ('definition','detail','formula','note')).lower()
        if re.search(r'或|并非|不是|未用|不使用|不采用|非期末|对照|替代|敏感性|\b(?:or|not|instead|alternative)\b',text):
            return None
        avg = re.search(r'\baverage\b|平均(?:总)?资产|资产.{0,4}平均',text)
        end = re.search(r'\bend\b|(?:期末|年末)(?:总)?资产',text)
        if bool(avg)==bool(end): return None
        if v.get('definition') not in ('average','end') and not (
                re.search(r'净利润|B002000000|net profit',text,re.I)
                and re.search(r'资产|A001000000|assets',text,re.I)
                and re.search(r'[/／]|除以|分母|divided by',text)):
            return None
        found.add('average' if avg else 'end')
    return found.pop() if len(found)==1 else None


def common_ols(a):
    models = rows(a,'models')
    if len(models)!=3: return False
    for i,m in enumerate(models):
        samples = ('base_full','basic_full') if i==0 else ('common_sample','base_on_common' if i==1 else 'extended_common')
        if str(m.get('estimator','')).lower()!='ols' or m.get('sample') not in samples: return False
        if m.get('intercept',True) is not True: return False
        if any(m.get(c,'cash')!='cash' for c in ('dep','dependent')): return False
        expected = ['rate','size'] + (['volatility'] if i==2 else [])
        if not m.get('spec') and ('intercept' not in m or not ('dep' in m or 'dependent' in m)
                                  or 'regressors' not in m): return False
        if 'regressors' in m and sorted(m['regressors'])!=sorted(expected): return False
        if any(m.get(k) for k in ('fe','weights','fixed_effects')): return False
        if m.get('spec') and ''.join(m['spec'].split())!='cash~'+'+'.join(expected): return False
    return True


def normalized_score(k,p,a,alias):
    if not alias: return prior.score(k,p)
    with tempfile.TemporaryDirectory(prefix='course8-roa-') as temp:
        folder = Path(temp)
        for name in ('panel.csv','unmatched.csv','entity_map.csv','evidence.csv','evidence.md'):
            if (p/name).is_file(): shutil.copyfile(p/name,folder/name)
        for name in ('analysis.py','requirements.txt'):
            if (p/name).is_file(): (folder/name).touch()
        for v in rows(a,'variables'):
            if v.get('name') in ('roa','pre_roa'): v['definition'] = alias
        (folder/'answer.json').write_text(json.dumps(a,ensure_ascii=False,allow_nan=False),'utf8')
        return prior.score(k,folder)


def score(k,folder,*,legacy_market=False):
    p = Path(folder)
    n = int(k[1:])
    variant = k in market27.IDS and not legacy_market
    a = load(p/'answer.json')
    alias = roa_alias(a) if n<=5 and isinstance(a,dict) else None
    with market27.variant(k if variant else None):
        b = normalized_score(k,p,a,alias)
    b.update(version=VERSION, task_form='market27' if variant else 'original')
    if n<=5 and not alias and isinstance(a,dict):
        declarations = [v for v in rows(a,'variables') if v.get('name') in ('roa','pre_roa')]
        if (any(v.get('definition') not in ('end','average') for v in declarations)
                or len({v.get('definition') for v in declarations})>1) and b.get('subtotal') is not None:
            b.update(status='review',subtotal=None)
            b.setdefault('pending',[]).append('ROA 定义存在歧义或缺乏公式依据')
            b.get('process',{}).pop('submission_hash',None)
            return b
    if alias:
        b['notes']['roa_alias'] = alias
        b['format_items'][0] = 0
        b['format_score'] = sum(b['format_items'])
    if k in market27.IDS or b.get('subtotal') is None or not b.get('process'):
        return b
    info, pts, notes = b['process'], b['points'], b['notes']
    pending = b['pending']
    if n==25 and (notes.get('model_alias') or not pts['模型'][1]):
        confirmed = common_ols(a) and not info['disagree'] and not info['derived'].get('common')
        pts['模型'][1] = pts['模型'][0] if confirmed else 0
        notes['model_alias'] = confirmed
        if confirmed:
            b['format_items'][0] = 0
            b['format_score'] = sum(b['format_items'])
    try:
        audit = upstream27.check(n, prior.table(k,p), a, p, notes)
    except (KeyError,ValueError,IndexError,TypeError,ArithmeticError,AssertionError) as exc:
        audit = {'unverified':'上游数据待核 '+str(exc)[:120]}
    info['upstream'] = audit
    if audit.get('unverified'):
        pending.append(audit['unverified'])
        b.update(status='review',subtotal=None)
        info.pop('submission_hash',None)
        return b
    if audit.get('unbalanced_firms'): pending.append('全期资格不符，存在缺年或多余年份')
    if audit.get('entire_column_mismatch'):
        pending.append('关键变量全列与参考不符 '+','.join(audit['entire_column_mismatch']))
    if 'tail' in audit:
        tail = audit['tail']
        notes['reference_tail_evidence'] = notes['tail_evidence']
        notes['tail_evidence'] = tail
        pending[:] = [s for s in pending if not s.startswith('缩尾证据不完整')]
        count = tail['expected']
        rate = tail['matched']/count if count else 1
        pts['缩尾决策'][1] = 3*rate if tail['confirmed'] else 0
        if not tail['confirmed'] or rate<1 or tail['missing_columns'] or any(tail['mismatches'].values()):
            pending.append('按所交成员核验，缩尾声明与明细未完全吻合')
    subtotal = sum(v for _,v in pts.values())
    b['subtotal'] = min(90,round(subtotal,9))
    b['before_cap'] = min(90,round(subtotal+sum(c['before']-c['after'] for c in info['caps'].values()),9))
    if pending:
        b['status'] = 'review'
        info['submission_hash'] = prior.submission_hash(p)
    else:
        b['status'] = 'draft'
        info.pop('submission_hash',None)
    return b


def resolve(b,folder,action,note):
    if b.get('version')!=VERSION: raise ValueError('评分版本不匹配')
    result = prior.resolve(dict(b,version=prior.VERSION),folder,action,note)
    return dict(result,version=VERSION)


def finalize(b,reproduction):
    if b.get('version')!=VERSION or b.get('missing') or b.get('pending'):
        raise ValueError('须完成 v2.7 交付与复核')
    result = prior.finalize(dict(b,version=prior.VERSION),reproduction)
    return dict(result,version=VERSION)
