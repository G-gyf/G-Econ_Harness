"""Offline dispositions for a frozen pending list. Does not change historical scores."""
import modules_runner, numpy as np,upstream27 as up
from pathlib import Path
import json,tempfile,shutil,csv
import modules_runner as m,judge293,judge26
base=m.BASE/'reports/Course8_v293'
def trial(b,t,p):
 a=m.read(p/'answer.json')
 if t in ('T02','T03'):
  next(v for v in a['variables'] if v['name']=='roa')['definition']='end'
 if t in ('T11','T18','T20'):
  next(v for v in a['operations'] if v.get('type')=='outliers')['method']='raw'
 if t=='T06':a['results']=[dict(zip(['loss_n','intercept','beta','size_beta','mean_p','ame'],a['results'][0],strict=True))]
 if t=='T21':a['task_id']=t
 with tempfile.TemporaryDirectory() as tmp:
  d=Path(tmp)/'output'
  shutil.copytree(p,d)
  m.put(d/'answer.json',a)
  return m.regrade_saved(t,d,m.read(p.parent/'run.json'))
dest=base/'adjudication'
dest.mkdir(exist_ok=True)
items={}
for row in list(csv.reader(open(base/'pending.csv',encoding='utf-8-sig')))[1:]:
 ag,b,t=row[:3];p=m.RESULTS/ag/b/t/'output'
 ref=m.read(base/(ag+'_'+b+'.json'))['hashes'][t]
 import course8_increment as inc
 assert [m.sha(p.parent/'run.json'),inc.submission_hash(p),m.sha(p.parent/'objective.json')]==ref
 if not (p/'answer.json').exists():
  import course8_resume as c
  assert c.failed_without_delivery(m.read(p.parent/'run.json'))
  items[ag+'/'+b+'/'+t]=dict(status='execution_zero',objective_pct=0)
  continue
 o=trial(b,t,p)

 assert o.get('subtotal') is not None and o['maximum']==90 and not o.get('missing')
 evidence={}
 if t=='T17':
  assert o['pending']==['仅部分尾部吻合，无法唯一确认实际方法']
  a=m.read(p/'answer.json')
  op=next(v for v in a['operations'] if v.get('type')=='outliers')
  assert set(op['columns'])=={'growth','lev'} and op['method']=='year_linear01'
  frame=judge26.table(t,p)
  z=frame.copy()
  up.identity(z,17,a,p)
  target,cols=up.base(17,o['notes'])
  sub=z.set_index(target.index.names)
  raw=target[cols].reindex(sub.index)
  assert a['entity_key']['type']=='stock_code'
  up.extra_values(17,o['notes'],raw,np.flatnonzero(~sub.index.isin(target.index)),frame.firm_id)
  assert np.isfinite(raw).all().all()
  pred=raw.copy()
  for name in op['columns']:
   g=raw[name].groupby(level=1)
   pred[name]=raw[name].clip(g.transform('quantile',q=.01),g.transform('quantile',q=.99))
  for col in cols:
   evidence[col]=dict(mismatch=int((~up.close(pred[col],sub[col])).sum()),changed=int((~up.close(pred[col],raw[col])).sum()))
   assert evidence[col]['mismatch']==0
  assert o['points']['缩尾决策'][1]==2 and not o['process']['disagree']
 else:
  assert o['status']=='draft' and not o['pending']
  assert not o['process']['upstream']['reference_mismatch']
 if t=='T21':
  evidence['gap']=o['process']['results']['mean_gap']
  evidence['points']={k:v for k,v in o['points'].items() if 'mean_gap' in k}
 m.put(dest/(b+'_'+t+'.json'),dict(recomputed=o,verification=evidence))
 items[ag+'/'+b+'/'+t]=dict(status='proposal',subtotal=o['subtotal'],objective_pct=o['subtotal']*100/90,
    format_score=3 if t=='T17' else 2,extra=o['process']['upstream']['extra'],disagree=o['process']['disagree'])
 print(t,o['subtotal'],evidence,flush=True)
for k,entry in items.items():
 ag,b,t=k.split('/')
 s=m.read(m.RESULTS/ag/b/'summary.json')
 entry['mean_after']=sum(r['objective_pct'] if r['objective_pct'] is not None else items[ag+'/'+b+'/'+r['id']]['objective_pct']
                         for r in s['rows'] if r['execution']!='not_started')/sum(r['execution']!='not_started' for r in s['rows'])
m.put(dest/'proposal.json',items)
print([(k,round(v['mean_after'],3)) for k,v in items.items()])
