"""Advisory checks based solely on explicit local dictionary statements."""
import re
from decimal import Decimal

SCALE={'亿':10**8,'千万':10**7,'百万':10**6,'万':10000,'千':1000,'百':100,'':1}
UNIT=r'(千万|百万|亿|万|千|百)?(元|股|吨|人|手|%|％|百分比|基点|bps?)'
SOURCE=re.compile(r'(?:单位(?:为|是|[:：])?|以)(?:人民币)?'+UNIT+r'(?=计|表示|$|[，。；,、）)\]／/])',re.I)
BARE=re.compile(r'(?:数量级|单位)(?:为|是|[:：])?(千万|百万|亿|万|千|百)(?=$|[，。；,、）)\]])')
CLAIM=re.compile(r'(?:换算|转换|折算)(?:成|为|至|到)(?:人民币)?'+UNIT+
                 r'(?:时|需|应|要|须|，|,)*(乘以?|×|\*|除以?|÷|/)(\d+(?:\.\d+)?(?:[eE][+-]?\d{1,3})?)(?![.\dEe万千亿%*/])',re.I)


def normalize(scale,unit):
    if unit in ('%','％','百分比'):
        return '比例',0.01
    if unit.lower() in ('bp','bps','基点'):
        return '比例',0.0001
    return unit,SCALE[scale or '']


def source(definition):
    text=re.sub(r'\s+','',definition)
    explicit={normalize(*m.groups()) for m in SOURCE.finditer(text)}
    separate={SCALE[m[1]] for m in BARE.finditer(text)}
    if separate:
        # A currency denomination alone does not imply a multiplier of one.
        bases={b for b,_ in explicit}
        if not bases and '人民币元' in text:
            bases={'元'}
        if len(bases)!=1 or '比例' in bases:
            return {'uncertain':True,'source':text[:200]}
        base=next(iter(bases))
        explicit={(b,f) for b,f in explicit if f!=1 or re.search(r'单位[为是:：]?(?:人民币)?'+base,text)}
        explicit.update((base,f) for f in separate)
    if len(explicit)>1:
        return {'uncertain':True,'source':text[:200]}
    if explicit:
        base,factor=explicit.pop()
        if factor!=1:
            return dict(base=base,to_base=factor,source=text[-160:])


def hints(notes,refs=None,task=None):
    result={}
    for file,fields in notes.items():
        for key,item in fields.items():
            if refs is not None and key not in refs:
                continue
            if task is not None:
                label=item.get('label','')
                if key not in task and not (len(label)>=2 and label[-min(3,len(label)):] in task):
                    continue
            info=source(item.get('definition',''))
            if info:
                result[file+'/'+key]=info
    return result


def review(notes,refs,evidence):
    """Compare an explicit, field-specific multiplier. Never infer executed math."""
    result=hints(notes,refs)
    if not result:
        return {}
    text=re.sub(r'\*\*','',evidence).replace(chr(96),'')
    text=re.sub(r'(?<![A-Za-z0-9_])[ \t]+|[ \t]+(?![A-Za-z0-9_])','',text)
    clauses=re.split('[；;。\\n]',text)
    for field,record in result.items():
        if 'to_base' not in record:
            continue
        key=field.rsplit('/',1)[1]
        for clause in clauses:
            match=re.search(r'(?<![A-Za-z_0-9])'+re.escape(key)+r'(?![A-Za-z_0-9])',clause)
            if not match:
                continue
            claim=CLAIM.search(clause,match.end())
            if not claim or re.search(r'[a-zA-Z_]|不应|不能|不宜|错误|误用',clause[match.end():claim.start()]):
                continue
            scale,unit,op,value=claim.groups()
            base,factor=normalize(scale,unit)
            if base!=record['base'] or len(value)>32:
                continue
            expected=Decimal(str(record['to_base']))/Decimal(str(factor))
            observed=Decimal(value)
            if op[0] in '除÷/':
                observed=Decimal(1)/observed if observed else None
            if observed!=expected:
                record['conflict']=dict(claim=claim[0],expected_multiplier=float(expected))
                break
    return result
