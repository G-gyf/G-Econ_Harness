"""Run from this project's root. Uses standard library only."""
import json,sys,re,math,shutil,datetime,hashlib
from pathlib import Path
from contextvars import ContextVar
legacy_compact=ContextVar("legacy_compact",default=False)
p=Path(__file__).resolve().parent
root=p.parents[1]
base=root/'benchmark/DEV03'
def read(f):return f.read_text('utf8')
def get(f):return json.loads(read(f))
tasks=get(base/'tasks.json')
packs=get(base/'packs.json')
gold=get(p/'gold.json')
from presentation import full
def render(t):
 return '# '+t['id']+'\n\n'+t['instruction']+'\n\n'+full(t)
def files(t,mode):
 if mode not in ('txt','raw','manual'):raise ValueError('txt/raw/manual')
 for n in packs[t['pack']]:
  m=n=='TRD_Mnth'; folder=base/'shared'
  yield folder/(n+('.csv' if m else '.xlsx'))
  if mode!='raw':yield folder/(n+'.txt')
 if mode=='manual':
  docs=list((base/'manuals'/t['pack']).glob('*.pdf'))
  if not docs:raise ValueError('No relevant manual for this pack')
  yield from docs
def check_inputs(paths):
 hashes=get(p/'hashes.json')
 for f in paths:
  if f.suffix!='.pdf' and hashes.get(f.name)!=digest(f):raise ValueError('Frozen input changed: '+f.name)
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def pack(k,mode='txt',label='trial',parent=None):
 if not re.fullmatch('[A-Za-z0-9_-]+',label):raise ValueError(label)
 t=tasks[k];paths=list(files(t,mode))
 check_inputs(paths)
 tag=datetime.datetime.now().strftime('%Y%m%d%H%M%S%f')
 d=(parent or root/'exports/DEV03')/f'{label}_{k}_{mode}_{tag}'
 (d/'data').mkdir(parents=True);(d/'output').mkdir()
 for f in paths:shutil.copyfile(f,d/'data'/f.name)
 (d/'TASK.md').write_text(render(t),'utf8')
 (d/'schema.json').write_text(json.dumps(t['schema'],indent=2),'utf8')
 (d/'task.json').write_text(json.dumps(dict(id=k,mode=mode,task=t,version=digest(base/'tasks.json'))),'utf8')
 return d
def valid(x,s):
 kind=s['type']
 if kind=='number':return type(x) in (int,float) and math.isfinite(x)
 if kind=='array':return isinstance(x,list) and all(valid(v,s['items']) for v in x) and (not s.get('uniqueItems') or len(set(x))==len(x))
 if kind=='string':return isinstance(x,str) and bool(x.strip())
 return type(x)=={'integer':int,'boolean':bool}[kind]
def equal(a,b,s):
 if s['type']=='number':return math.isclose(a,b,rel_tol=0,abs_tol=0.5*10**(-s['x-decimals'])+2*math.ulp(float(b)))
 if s['type']=='array':
  if s.get('uniqueItems'):return set(a)==set(b)
  return len(a)==len(b) and all(equal(x,y,s['items']) for x,y in zip(a,b))
 return a==b
def score(k,a,reference=None):
 if not isinstance(a,dict):raise ValueError('JSON object required')
 props=tasks[k]['schema']['properties'];g=gold[k] if reference is None else reference
 bad=[j for j,s in props.items() if j not in a or not valid(a[j],s)]
 wrong=[j for j in g if j not in bad and not equal(a[j],g[j],props[j])]
 constraints=[]
 groups={'Q13':[('age_symbol','listing_symbol')],'Q15':[('current','lag','growth')],
         'Q16':[('firm_year','annual_mean','firm_mean')],
         'Q17':[('margin_code','roa_code'),('margin_symbol','roa_symbol')]}
 for names in ([] if legacy_compact.get() else groups.get(k,[])):
  if not set(names).intersection(bad):
   label='distinct:'+','.join(names)
   constraints.append(label)
   if len({a[j].strip() for j in names})!=len(names):wrong.append(label)
 for j in {'Q14':['code_name'],'Q17':['margin_code','roa_code']}.get(k,[]):
  if not legacy_compact.get() and j not in bad:
   constraints.append('identifier:'+j)
   if not re.fullmatch('[A-Za-z][A-Za-z0-9_]*',a[j]):wrong.append(j)
 if k=='Q18' and not bad:
  constraints.extend(['valid:primary','valid:alternative','distinct:primary,alternative'])
  for j in ['primary','alternative']:
   if a[j] not in gold['Q12']['fields']:wrong.append(j)
  if a['primary']==a['alternative']:wrong.append('same definition')
 return dict(format=bad+sorted(set(a)-set(props)),wrong=wrong,checked=len(g),constraints=constraints,open_fields=sorted(set(props)-set(g)),review='pending')
def unique(items):
 if len(items)!=len(dict(items)):raise ValueError('duplicate JSON key')
 return dict(items)
def grade(d):
 t=get(d/'task.json');k=t['id'];out=d/'output'
 if 'research' in t:
  import compact
  compact.check(k,d)
  return grade_output(k,out)
 if t.get('task')!=tasks[k] or get(d/'schema.json')!=tasks[k]['schema'] or t['version']!=digest(base/'tasks.json') or read(d/'TASK.md')!=render(tasks[k]):raise ValueError('task version mismatch')
 check_inputs(files(tasks[k],t['mode']))
 if any(digest(f)!=digest(d/'data'/f.name) for f in files(tasks[k],t['mode'])):raise ValueError('data changed')
 return grade_output(k,out)

def grade_output(k,out,reference=None):
 result=score(k,json.loads((out/'answer.json').read_text('utf-8-sig'),object_pairs_hook=unique),reference)
 missing=[]
 if not (out/'evidence.md').is_file() or not read(out/'evidence.md').strip():missing.append('evidence')
 if tasks[k]['code'] and not any(x.stat().st_size for x in out.glob('analysis.*') if x.suffix.lower() in ('.py','.do','.r','.ipynb')):missing.append('code')
 if tasks[k]['chart'] and (not (out/'figure.png').is_file() or not (out/'figure.png').read_bytes().startswith(b'\x89PNG\r\n\x1a\n')):missing.append('png')
 result['missing']=missing
 for filename in tasks[k]['outputs'].get('tables',[]):
  file=out.parent/filename
  if not file.exists():missing.append(filename)
  elif not same_table(p/file.name,file):result['wrong'].append(filename)
 return result

def same_table(ref,actual):
 import csv
 def rows(f):
  with f.open(encoding='utf-8-sig',newline='') as fp:return list(csv.reader(fp))
 x,y=rows(ref),rows(actual)
 if len(x)!=len(y) or not y or x[0]!=y[0]:return False
 for a,b in zip(x[1:],y[1:]):
  if len(a)!=len(b):return False
  for col,u,v in zip(x[0],a,b):
   if col in ('firm_id','year','security','variable'):
    if u!=v:return False
   else:
    places=2 if col in ('debt','assets','profit') or a[0] in ('assets','debt','profit') else 4
    try:
     if col=='count':
      if float(u)!=float(v):return False
     elif not equal(float(u),float(v),{'type':'number','x-decimals':places}):return False
    except ValueError:return False
 return True
if __name__=='__main__':
 if sys.argv[1]=='pack':print(pack(*sys.argv[2:]))
 elif sys.argv[1]=='grade':
  result=grade(Path(sys.argv[2]));print(json.dumps(result))
  sys.exit(int(any(result[x] for x in ['wrong','format','missing'])))
 else:raise ValueError('pack Q01 txt NAME | grade RUN_DIR')

