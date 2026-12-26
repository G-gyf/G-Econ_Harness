"""Derive audit triggers from public actions, input metadata and submitted artifacts."""
import json
import re
from pathlib import Path
import data_tools as dt
import pipeline
import research_policy as policy
import samples
from project import digest


def record(state, name, result, **inputs):
    event = dict(round=state['rounds'], check=name, inputs=inputs, result=result)
    state.setdefault('automatic_checks', []).append(event)
    return event


def remember(state, key, value, origin):
    """Separate execution facts from declarations and never grant approval."""
    current=state.setdefault('auto_memory', {})
    prior=current.get(key)
    if prior and prior['value']==value and prior['origin']==origin:
        return prior['revision']
    revision=(prior['revision'] if prior else 0)+1
    item=dict(key=key,round=state['rounds'],origin=origin,value=value,revision=revision)
    current[key]=item
    state.setdefault('auto_history',[]).append(item)
    return revision


def _indexed(frame):
    key='__audit_row__'
    while key in frame.columns:
        key+='_'
    return frame.assign(**{key:range(len(frame))}),key


def _time_check(df, final, params):
    """Check exact-year pairing independently by a validated self join."""
    import numpy as np
    import pandas as pd
    cols=params['entity']+[params['year']]
    def keys(frame):
        keys=frame[cols].astype('string').copy()
        keys.columns=[f'id{i}' for i in range(len(keys.columns))]
        keys['year']=pd.to_numeric(keys.pop(keys.columns[-1])).astype('int64')
        return keys.reset_index(drop=True)
    now=keys(df)
    prior=now.copy()
    op=params['method']
    prior['year']+=params['periods']*(-1 if op=='lead' else 1)
    x=pd.to_numeric(df[params['column']]).astype(float).reset_index(drop=True)
    prior['ref']=x
    joined=now.merge(prior,how='left',validate='1:1',indicator=True)
    expected=joined.ref
    if op=='growth':
        expected=x/expected.replace(0,np.nan)-1
    elif op=='difference':
        expected=x-expected
    y=pd.to_numeric(final[params['variable']]).astype(float)
    if not now.equals(keys(final)):
        return dict(level='FAIL',reason='变换改变了主键或顺序')
    errors=int((~np.isclose(expected,y,equal_nan=True,rtol=1e-10,atol=1e-12)).sum())
    return dict(level='FAIL' if errors else 'PASS',errors=errors,periods=params['periods'],
                missing_year=int((joined['_merge']=='left_only').sum()),method=op)


def after_tool(root,state,step,result):
    name=result.get('dataset')
    if not name:
        return
    info=pipeline.registry(root)[name]
    fact={k:info[k] for k in ('operation','parents','parameters','rows','sha256')}
    remember(state,'dataset/'+name,fact,'tool')
    op=step['tool']
    params=info['parameters']
    if info['operation']=='derive':
        remember(state,'formula/'+params['variable'],dict(dataset=name,source=info['parents'][0],
                 **params),'tool')
    check=None
    if op in ('describe_table','group_statistics','winsorize'):
        src=info['parents'][0]
        raw,key=_indexed(pipeline.fetch(root,src))
        if op=='winsorize':
            final=pipeline.fetch(root,name).assign(**{key:range(info['rows'])})
            check=policy.audit_winsor(root,raw,final,[key],params['columns'],params['by'],
                                      params['options']['lower'],params['options']['upper'])
            rule='tails'
        else:
            check=policy.audit_common_sample(root,raw,[key],params['columns'])
            if check['excluded'] and check['level']=='PASS':
                check['level']='INFO'
                check['note']='存在逐列缺失，正式同样本分析请核对实际估计成员。'
            rule='summary'
        check['key_basis']='source_row_position'
        record(state,rule,check,dataset=name,source=src)
    elif op=='panel_change':
        src=info['parents'][0]
        df=pipeline.fetch(root,src)
        check=_time_check(df,pipeline.fetch(root,name),params)
        record(state,'time_keys',check,dataset=name,source=src)
    if check:
        result['audit']=check
        if check['level'] in ('WARN','FAIL'):
            result['level']=check['level']


def check_dependencies(state, names, registry):
    """A failed transformation cannot be consumed later via an independent step."""
    used=set()
    pending=list(names)
    while pending:
        name=pending.pop()
        if name not in used and name in registry:
            used.add(name)
            pending.extend(registry[name]['parents'])
    for evt in state.get('automatic_checks',[]):
        if evt['inputs'].get('dataset') in used and evt['result']['level']=='FAIL':
            raise ValueError('上游计算未通过独立复核，请修正后另存新表 '+evt['inputs']['dataset'])


def _objects(answer,key):
    value=answer.get(key)
    return [v for v in value if isinstance(v,dict)] if isinstance(value,list) else []


def _identity_table(root,answer):
    """Use only a unique, explicitly cited annual security-to-entity source."""
    choices=[]
    labels=(('证券代码','股票代码','stock_code'),('上市公司ID','企业ID','company_id'),
            ('统计截止日期','年末日期','年份','year'))
    for src in _objects(answer,'sources'):
        path=src.get('file')
        if not isinstance(path,str) or Path(path).suffix.lower() not in ('.xlsx','.csv','.parquet'):
            continue
        if path not in json.loads((root/'inputs.json').read_text('utf8')):
            continue
        if path.endswith('.parquet'):
            import pyarrow.parquet as pq
            names=pq.read_schema(dt.source(root,path)).names
        else:
            names=dt.headers(root,path,sheet=src.get('sheet',0))['columns']
        hits=[[k for k in aliases if k in names] for aliases in labels]
        if all(len(h)==1 for h in hits):
            choices.append((path,src.get('sheet',0),[h[0] for h in hits]))
    if len(choices)==1:
        path,sheet,cols=choices[0]
        return dt.frame(root,path,sheet)[0],cols,path
    return None


def _identity(root,answer,frame,keys):
    mapping=_identity_table(root,answer)
    if not mapping:
        return [('identity',dict(level='WARN',reason='无法唯一定位年度身份表，请核实来源、字段和工作表。'))]
    table,cols,path=mapping
    offsets=set()
    unknown=False
    for v in _objects(answer,'variables'):
        lag=v.get('lag')
        if type(lag) is int and 0<=lag<=9999:
            if lag:
                offsets.add(lag)
        elif isinstance(lag,str) and re.fullmatch(r'\s*t\s*-\s*\(t\s*-\s*1\)\s*',lag,re.I):
            offsets.add(1)
        else:
            unknown=True
    findings=[]
    for lag in sorted(offsets or {0}):
        check=policy.audit_identity(root,table,*cols,periods=lag,reference=frame,reference_keys=keys)
        check.update(source=path,periods=lag)
        if unknown:
            check.update(level='WARN',reason='存在未识别的时间声明，仅核对明确的期数。')
        findings.append(('identity',check))
    return findings


def _tables(root,answer,checks):
    if checks.get('table'):
        return [checks['table']]
    return [p.name for p in (root/'output').glob('*.csv')
            if not p.is_symlink() and isinstance(answer.get('artifacts'),list)
            and p.name in answer['artifacts']]


def candidate(root,state,answer,cfg):
    """Returns structured conflicts and advisory checks; does not modify output."""
    events=[]
    checks=cfg.get('public_checks',{})
    out=root/'output'
    current=state['lineage'][-1]
    versions={}
    for kind in ('sources','variables','samples','models','operations','results'):
        for i,item in enumerate(_objects(answer,kind)):
            name=item.get('name') or str(i)
            key=kind+'/'+str(name)
            if key in versions:
                key+=f'#{i}'
            if kind=='results':
                item={k:v for k,v in item.items() if type(v) in (int,float,bool)}
            versions[key]=remember(state,key,item,'submitted')
    for field,entry in state.get('field_registry',{}).items():
        versions['binding/'+field]=remember(state,'binding/'+field,entry,'controller')
    versions['artifacts']=remember(state,'artifacts',current['artifacts'],'controller')
    current['memory_versions']=versions
    for name in current.get('datasets',{}):
        entry=state.get('auto_memory',{}).get('dataset/'+name)
        if entry:
            versions['dataset/'+name]=entry['revision']

    for v in _objects(answer,'variables'):
        name=v.get('name')
        registered=state.get('research',{}).get('variable/'+str(name))
        if registered and v.get('definition') and registered['definition']!=v['definition']:
            events.append(record(state,'definition',dict(level='WARN',
                reason='登记与提交定义文本不同，请核实是否同义。',revision=registered['revision']),variable=name))
        known=state.get('auto_memory',{}).get('formula/'+str(name))
        if not known or known['value']['dataset'] not in current.get('datasets',{}):
            continue
        actual=known['value']
        mismatch={k:[v[k],actual[k]] for k in ('formula','periods','method')
                  if k in v and k in actual and v[k]!=actual[k]}
        if mismatch:
            events.append(record(state,'formula',dict(level='WARN',different=mismatch),variable=name))
    files=_tables(root,answer,checks)
    for file in files:
        path=out/file
        if not path.is_file() or path.is_symlink() or path.parent!=out:
            continue
        import pandas as pd
        df=pd.read_csv(path,dtype='string',keep_default_na=False,na_values=[''])
        keys=next((ks for ks in (['firm_id','year'],['stock_code','year'],['stock','month'])
                   if set(ks)<=set(df)),None)
        facts=dict(rows=len(df),sha256=digest(path),columns=list(df.columns))
        if keys:
            _,facts['members']=samples.members(df,keys)
            if not samples.clean(facts['members']):
                events.append(record(state,'keys',dict(level='WARN',stats=facts['members']),file=file))
        versions['table/'+file]=remember(state,'table/'+file,facts,'controller')
        if len(files)==1:
            declared=_objects(answer,'samples')
            if declared and type(declared[0].get('n')) is int and declared[0]['n']!=len(df):
                events.append(record(state,'rows',dict(level='WARN',reported=declared[0]['n'],
                                                       observed=len(df)),file=file))
        entity=answer.get('entity_key')
        if keys and keys[-1]=='year' and isinstance(entity,dict) and entity.get('type')=='stock_code':
            try:
                for kind,result in _identity(root,answer,df,keys):
                    events.append(record(state,kind,result,file=file))
            except (ValueError,KeyError,TypeError,OSError,IndexError) as exc:
                events.append(record(state,'identity',dict(level='WARN',reason=str(exc)[:180]),file=file))
        for item in _objects(answer,'results'):
            summary=item.get('summary')
            if not isinstance(summary,dict):
                continue
            cols=[k for k,v in summary.items() if k in df and isinstance(v,dict)]
            if cols:
                indexed,key=_indexed(df)
                check=policy.audit_common_sample(root,indexed,keys or [key],cols)
                check['count_mismatch']=[k for k in cols if 'count' in summary[k]
                                         and summary[k]['count']!=check['valid'][k]]
                if check['excluded'] or check['count_mismatch']:
                    check['level']='WARN'
                events.append(record(state,'summary',check,file=file))
        for item in _objects(answer,'operations'):
            if item.get('type')!='outliers' or item.get('method') not in ('linear01','year_linear01'):
                continue
            cols=item.get('columns')
            by=['year'] if item['method']=='year_linear01' else []
            if not isinstance(cols,list) or not cols or not all(isinstance(k,str) for k in cols):
                continue
            if not set(cols+by)<=set(df):
                continue
            if not all('before_'+k in df for k in cols):
                events.append(record(state,'tails',dict(level='INFO',verified=False,
                    reason='无对应原值列，未独立复核阈值。'),file=file))
                continue
            indexed,key=_indexed(df)
            raw=indexed.assign(**{k:df['before_'+k] for k in cols})
            check=policy.audit_winsor(root,raw,indexed,[key],cols,by,.01,.99)
            events.append(record(state,'tails',check,file=file))
    current['automatic_checks']=events
    return events
