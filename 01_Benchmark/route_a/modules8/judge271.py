"""v2.7.1 keeps all numeric rubrics. Resolve only verifiable mismatches."""
import judge27 as previous

VERSION = 'course8-v2.7.1'
same = previous.same


def confirmed(reason, info):
    upstream = info.get('upstream', {})
    if upstream.get('unverified') or info.get('error'):
        return False
    if reason == '按所交成员核验，缩尾声明与明细未完全吻合':
        tail = upstream.get('tail', {})
        return bool(tail.get('expected', 0) > tail.get('matched', 0)
                    or tail.get('missing_columns') or any(tail.get('mismatches', {}).values()))
    if reason == '全期资格不符，存在缺年或多余年份':
        return bool(upstream.get('unbalanced_firms'))
    if reason.startswith('关键变量全列与参考不符 '):
        return bool(upstream.get('entire_column_mismatch'))
    if reason.startswith('派生列不符 '):
        return any(info.get('derived', {}).values())
    if reason.startswith('明细复算差异 '):
        return bool(info.get('disagree'))
    if reason.startswith('结论判断 '):
        return bool(info.get('judgments'))
    if reason == '收益题原始数据对照不符':
        return any(info.get('source', {}).values())
    return False


def classify(b):
    b['version'] = VERSION
    info = b.get('process', {})
    b['diagnostics'] = []
    if (b.get('status')!='review' or not b.get('pending') or b.get('subtotal') is None
            or b.get('missing') or not info.get('submission_hash') or info.get('error')):
        return b
    pending = []
    for reason in b['pending']:
        if confirmed(reason, info):
            b['diagnostics'].append(reason)
        else:
            pending.append(reason)
    b['pending'] = pending
    if not pending:
        b['status'] = 'draft'
    return b


def score(k, folder, *, legacy_market=False):
    return classify(previous.score(k, folder, legacy_market=legacy_market))


def resolve(b, folder, action, note):
    if b.get('version')!=VERSION: raise ValueError('评分版本不匹配')
    result = previous.resolve(dict(b, version=previous.VERSION), folder, action, note)
    return dict(result, version=VERSION)


def finalize(b, reproduction):
    if b.get('version')!=VERSION: raise ValueError('评分版本不匹配')
    if 'delivery' in b and not b['delivery'].get('accepted'):
        raise ValueError('交付未在时限内确认')
    result = previous.finalize(dict(b, version=previous.VERSION), reproduction)
    return dict(result, version=VERSION)
