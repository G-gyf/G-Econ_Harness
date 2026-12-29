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


def annual_offsets(answer):
    """Recognize explicit annual offsets. Annual growth consumes a second input year."""
    offsets=set()
    unknown=False
    for v in _objects(answer,'variables'):
        lag=v.get('lag')
        if isinstance(lag,str):
            m=re.fullmatch(r'\s*t\s*(?:[-−]\s*([0-9]{1,4}))?\s*',lag,re.I)
            if m:lag=int(m[1] or 0)
        if type(lag) is int and 0<=lag<=9999:
            if lag:
                offsets.add(lag)
            desc=str(v.get('definition',''))
            if re.search(r'同比增长率|year.over.year growth|\byoy[_ ]growth\b|(?:revenue|sales)_growth_lag\d+\b',desc,re.I):
                window=re.search(r'连续([一二三四五六七八九十]|[1-9][0-9]?)个?自然年',desc)
                length=1
                if window:
                    length=int(window[1]) if window[1].isdigit() else '一二三四五六七八九十'.index(window[1])+1
                if length>10:unknown=True
                else:offsets.update(range(lag+1,lag+length+1))
        elif isinstance(lag,str) and re.fullmatch(r'\s*t\s*-\s*\(t\s*-\s*1\)\s*',lag,re.I):
            offsets.add(1)
        else:
            unknown=True
    return offsets,unknown

def annual_scopes(answer,frame):
    """Restrict a variable's history checks to rows on which that variable is used."""
    scopes={}
    for v in _objects(answer,'variables'):
        offsets,_=annual_offsets({'variables':[v]})
        name=v.get('name')
        if isinstance(name,str) and name in frame:
            active=frame[name].notna() & frame[name].astype(str).str.strip().ne('')
        else:
            active=frame.index.to_series().notna()
        for lag in offsets:
            scopes[lag]=active if lag not in scopes else scopes[lag]|active
    result={k:frame.loc[mask] for k,mask in scopes.items() if mask.any()}
    if not result or not all(mask.all() for mask in scopes.values()):
        result[0]=frame
    return result

def _identity(root,answer,frame,keys):
    mapping=_identity_table(root,answer)
    if not mapping:
        return [('identity',dict(level='WARN',reason='无法唯一定位年度身份表，请核实来源、字段和工作表。'))]
    table,cols,path=mapping
    _,unknown=annual_offsets(answer)
    findings=[]
    for lag,subset in sorted(annual_scopes(answer,frame).items()):
        check=policy.audit_identity(root,table,*cols,periods=lag,reference=subset,reference_keys=keys)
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


def _standard_rows(state,df,file,keys,task):
    """Column conventions are hints only. They do not establish research intent."""
    import frame_audit
    import judgment
    events=[]
    body=judgment.subject(task)
    if {'available_at','decision_at'}<=set(df) and re.search('预测|公开|可得|信息|样本外|forecast',body,re.I):
        check=frame_audit.check('prediction',df,released='available_at',cutoff='decision_at',inclusive=True)
        if check.get('equal'):
            check.update(level='WARN',reason='存在同时点信息，核实边界是否含当期。')
        if check['level']=='FAIL':
            check.update(level='WARN',reason='明细有晚于决策的公开时间，核对是否参与预测。')
        events.append(record(state,'prediction',check,file=file,origin='inferred_columns'))
    if keys and 'model_id' in df and re.search('共同样本|同一样本|同一批观测|样本一致',body):
        groups=df.groupby('model_id',sort=False)
        if not 2<=groups.ngroups<=20 or df.model_id.isna().any():
            check=dict(level='WARN',reason='未能明确分离比较模型的样本。')
        else:
            frames=iter(groups)
            _,first=next(frames)
            comparisons=[frame_audit.check('sample',other,first,keys=keys) for _,other in frames]
            check=dict(level='WARN' if any(x['level']!='PASS' for x in comparisons) else 'PASS',
                       comparisons=comparisons[:4],different=sum(x['level']=='FAIL' for x in comparisons))
        events.append(record(state,'sample',check,file=file,origin='inferred_columns'))
    return events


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
        if (cfg.get('benchmark') or cfg.get('research_checks')) and cfg.get('mode')=='M0' and (
                'model_id' in df or {'available_at','decision_at'}<=set(df)):
            inferred=_standard_rows(state,df,file,keys,(root/'TASK.md').read_text('utf8'))
            events.extend(inferred)
            if any(e['check']=='sample' for e in inferred):
                keys=['model_id']+keys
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
                ref=df.drop_duplicates(keys[1:]) if keys[0]=='model_id' else df
                for kind,result in _identity(root,answer,ref,keys[-2:]):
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


def final_membership(root, state, task, left):
    """Compare final annual keys with dated identity records, without using gold data."""
    import judgment
    import pandas as pd
    body=judgment.subject(task)
    balanced=re.search(r'(\d{4})\s*[至—–~-]\s*(\d{4})\s*各年末均(?:已)?上市',body)
    lag='身份有效' in body and '上一自然年' in body and '差分' in body
    if not balanced and not lag:
        return []
    def event(level,reason,**facts):
        return [record(state,'final_membership',dict(level=level,reason=reason,**facts))]
    try:
        manifest=json.loads((root/'inputs.json').read_text('utf8'))
        names=[n for n in manifest if Path(n).stem=='上市公司基本信息' and Path(n).suffix in ('.xlsx','.csv')]
        out=root/'output/evidence.csv'
        if len(names)!=1 or left()<5 or out.is_symlink() or out.stat().st_size>8_000_000:
            return event('WARN','最终成员核验缺少唯一身份来源、明细或读取预算')
        name=names[0]
        p=dt.source(root,name)
        if p.stat().st_size>8_000_000 or digest(p)!=dt.expected_hash(root,name,manifest):
            return event('WARN','身份来源过大或输入指纹变化，未核验')
        ref,_=dt.frame(root,name)
        ev=pd.read_csv(out,dtype=str,usecols=['firm_id','year'])
        if ev.empty or ev.isna().any().any() or not ev.year.str.fullmatch(r'\d{4}').all():
            return event('WARN','最终成员键缺失或年度无效')
        ref=ref.dropna(subset=['上市公司ID','股票代码','统计截止日期']).copy()
        ref['date']=pd.to_datetime(ref['统计截止日期'],errors='coerce')
        ref=ref[ref.date.dt.is_year_end].copy()
        ref['year']=ref.date.dt.year
        keys=[key for key in ('股票代码','上市公司ID') if ev.firm_id.isin(ref[key]).all()]
        if len(keys)!=1:
            return event('WARN','无法唯一对应最终企业与身份表')
        key=keys[0]
        ref=ref[ref[key].isin(ev.firm_id)]
        if ref.groupby(key)['上市公司ID'].nunique().gt(1).any() or ref.duplicated([key,'year']).any():
            return event('WARN','跨期身份或年度匹配不唯一')
        if balanced:
            start,end=map(int,balanced.groups())
            if end<start or end-start>100:
                return event('WARN','无法确认连续上市期间')
            dates=pd.to_datetime(ref['首次上市日期'],errors='coerce')
            on_time=ref.loc[dates.dt.year<=start,key]
            late=ref.loc[dates.dt.year>start,key]
            bad=set(late)-set(on_time)
            if bad:
                return event('FAIL','最终样本含起始年末后才上市的企业，请检查筛选集合是否在合并后生效，重新分组并估计。',
                             firms=len(bad),rows=int(ev.firm_id.isin(bad).sum()),start=start)
            if dates.isna().any() or ref.groupby(key)['首次上市日期'].nunique().gt(1).any():
                return event('WARN','首次上市日期缺失或不一致')
            if not ev.year.astype(int).between(start,end).all() or ev.groupby('firm_id').year.nunique().ne(end-start+1).any():
                return event('WARN','请核对最终样本是否覆盖完整研究期')
        if lag:
            pairs=set(zip(ref[key],ref.year))
            missing=sum((k,int(y)-1) not in pairs for k,y in ev[['firm_id','year']].itertuples(index=False,name=None))
            if missing:
                return event('WARN','上年可未上市，但存在缺上年身份快照的差分，请核实跨期身份依据。',rows=missing)
        return event('PASS','已核对适用的上市日期或上年身份快照',rows=len(ev))
    except (ValueError,TypeError,KeyError,OSError,IndexError,ImportError,OverflowError) as exc:
        return event('WARN','最终成员核验未完成 '+type(exc).__name__)
