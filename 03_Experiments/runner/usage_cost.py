"""Offline Flash token estimates. No API calls or billing credentials."""
# https://api-docs.deepseek.com/zh-cn/quick_start/pricing/
PRICE_SNAPSHOT='flash-cny-2026-12-20'
FLASH={'deepseek-v4-flash','deepseek-flash','deepseek-v4.1-flash-1214'}
COLUMNS=['cacheMissTokens','apiModels','usageMissing','priceSnapshot',
         'estimatedCnyOffPeak','estimatedCnyPeak']


def count(n):
    return type(n) is int and n>=0


def summarize_usage(usage,model):
    rows=[u for u in usage if isinstance(u,dict) and u]
    result={'usageMissing':len(usage)-len(rows)}
    names={u['api_model'] for u in rows if isinstance(u.get('api_model'),str)}
    if names:
        result['apiModels']='|'.join(sorted(names))
    if not rows or result['usageMissing']:
        return result
    for field,key in [('total_tokens','totalTokens'),('prompt_tokens','inputTokens'),
                      ('completion_tokens','outputTokens'),('prompt_cache_hit_tokens','cacheReadTokens'),
                      ('prompt_cache_miss_tokens','cacheMissTokens')]:
        if all(count(u.get(field)) for u in rows):
            result[key]=sum(u[field] for u in rows)
    details=[u.get('completion_tokens_details') for u in rows]
    if all(isinstance(d,dict) and count(d.get('reasoning_tokens')) for d in details):
        result['reasoningTokens']=sum(d['reasoning_tokens'] for d in details)
    if str(model).lower() not in FLASH or any(name.lower() not in FLASH for name in names):
        return result
    if not all(k in result for k in ('cacheReadTokens','cacheMissTokens','inputTokens','outputTokens')):
        return result
    if any(u['prompt_cache_hit_tokens']+u['prompt_cache_miss_tokens']!=u['prompt_tokens'] for u in rows):
        return result
    # Hundredths of a yuan per million tokens. Reasoning is already included.
    amount=2*result['cacheReadTokens']+100*result['cacheMissTokens']+400*result['outputTokens']
    return dict(result,priceSnapshot=PRICE_SNAPSHOT,estimatedCnyOffPeak=amount/100_000_000,
                estimatedCnyPeak=2*amount/100_000_000)
