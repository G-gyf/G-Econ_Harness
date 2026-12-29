"""Per-run research declarations and observed execution facts."""
import csv
import json
import re
from project import digest,catalog,save

def changes(state,action):
    items=action.get('research',[])
    if not isinstance(items,list):
        raise ValueError('research must be a list')
    if items and action['action'] not in ('update_plan','request_approval','execute_plan','run_code'):
        raise ValueError('attach research to update_plan, execute_plan, request_approval or run_code')
    seen=set()
    updates={}
    for item in items:
        if not isinstance(item,dict) or item.get('kind') not in ('decision','sample','variable'):
            raise ValueError('invalid research kind')
        for field in ('name','definition','reason'):
            if not isinstance(item.get(field),str) or not item[field].strip():
                raise ValueError('research needs name, definition, reason')
        key=item['kind']+'/'+item['name'].strip()
        if key in seen:
            raise ValueError('duplicate research key')
        seen.add(key)
        prior=state.get('research',{}).get(key)
        extra={}
        if item['kind']=='decision' and ('judgment' in state or state.get('scientific_mode')):
            from decision_review import metadata
            extra['basis']=metadata(item)
            if action.get('major') or (prior or {}).get('major'):
                extra['major']=True
        if prior and prior['definition']==item['definition'] and (
                not extra or (prior.get('basis',{})==extra['basis'] and prior.get('major')==extra.get('major') and prior['reason']==item['reason'])):
            continue
        updates[key]=dict(definition=item['definition'],reason=item['reason'],
                          revision=prior['revision']+1 if prior else 1,**extra)
    if state.get('project_rules'):
        from research_project import check_updates
        check_updates(state,updates)
    return updates

def apply(state,updates,approved):
    for key,entry in updates.items():
        record=dict(entry,round=state['rounds'],approved=approved,origin='model')
        state.setdefault('research',{})[key]=record
        state.setdefault('revisions',[]).append(dict(record,key=key))
    if updates:
        state['valid_program']=False

def observe(state,step,result):
    if 'rows' in result and step['tool'] in ('profile','verify_rows'):
        args=step['args']
        state.setdefault('observed_tables',[]).append(dict(
            round=state['rounds'],file=args['file'],sheet=args.get('sheet',0),
            rows=result['rows'],expected=args.get('expected'),level=result['level']))

def snapshot(root,state):
    artifacts=catalog(root/'output')
    counts={}
    for name in artifacts:
        p=root/'output'/name
        try:
            if p.suffix.lower()=='.csv':
                import csv
                with p.open(encoding='utf-8-sig',newline='') as f:
                    rows=csv.reader(f,strict=True)
                    next(rows,None)
                    counts[name]=sum(1 for row in rows if row)
            elif p.suffix.lower()=='.parquet':
                import pyarrow.parquet as pq
                counts[name]=pq.ParquetFile(p).metadata.num_rows
        except Exception:
            counts[name]=None
    last=state.get('lineage',[])
    previous=last[-1]['output_rows'] if last else {}
    delta={k:n-previous[k] for k,n in counts.items()
           if n is not None and previous.get(k) is not None and n!=previous[k]}
    record=dict(round=state['rounds'],available_inputs=digest(root/'inputs.json'),
        artifacts=artifacts,output_rows=counts,changes_vs_previous_output=delta,
        definitions={k:v['revision'] for k,v in state.get('research',{}).items()})
    state.setdefault('lineage',[]).append(record)
    return delta

def context(state):
    return {k:dict(definition=v['definition'],revision=v['revision'],approved=v['approved'],
                   **({'needs_review':v['needs_review']} if v.get('needs_review') else {}))
            for k,v in state.get('research',{}).items()}

def observed_fields(out,labels):
    # Static references and header names are not proof of a variable definition.
    tables={}
    for path in sorted(out.glob('*.csv'))[:12]:
        if not path.is_file() or path.is_symlink():
            continue
        try:
            with path.open(encoding='utf-8-sig',newline='') as f:
                header=next(csv.reader(f),[])
                if header:
                    tables[path.name]=[name[:80] for name in header[:40]]
        except (csv.Error,UnicodeError,OSError):
            continue
    return dict(confirmed=False,references=dict(sorted(labels.items())[:40]),columns=tables)


def export(root,state):
    save(root/'research.json',{k:state.get(k,[]) for k in
        ('revisions','observed_tables','lineage','approvals','member_checks','registry_audit','field_audit',
         'automatic_checks','auto_history')} | {'current':state.get('research',{}),'computed':state.get('computed',{}),
         'field_registry':state.get('field_registry',{}),'auto_memory':state.get('auto_memory',{})})



def dictionary_conflicts(state,notes,tokens,evidence):
    """Only exact field IDs whose declared meaning names a different dictionary entry."""
    issues=[]
    for key,entry in state.get('research',{}).items():
        if not key.startswith('variable/'):
            continue
        old=key.split('/',1)[1]
        sources=[(file,fields) for file,fields in notes.items() if old in fields]
        if len(sources)!=1:
            continue
        file,fields=sources[0]
        declared=re.split(r'[，,。；;：:\n]',entry['definition'],1)[0].strip()
        label=fields[old]['label']
        if len(declared)<3 or label==declared:
            continue
        targets=[k for k,f in fields.items() if f['label']==declared]
        if len(targets)!=1:
            continue
        new=targets[0]
        if old not in tokens and new not in tokens:
            continue
        # A mention in a dictionary excerpt alone never authorizes a change.
        text=evidence.translate(str.maketrans('','',chr(96)+'*'))
        mapped=bool(new in tokens and re.search(
            r'(?<![\w])'+re.escape(new)+r'\s*[（(]\s*'+re.escape(declared)+r'\s*[）)]',text))
        issues.append(dict(key=key,file=file,actual=label,declared=declared,
                           candidate=new,confirmed_in_evidence=mapped))
    return issues


def reconcile(state,cfg,reason):
    """Synchronize only explicitly corrected, run-local metadata after validation."""
    latest=state['lineage'][-1]
    reason=reason.strip() if isinstance(reason,str) else ''
    local={item['key'] for item in state.get('revisions',[]) if item['revision']==1}
    records=state.get('research',{})
    for issue in latest.get('registry_conflicts',[]):
        key=issue['key']
        target='variable/'+issue['candidate']
        if key not in records:
            continue
        entry=records[key]
        old=key.split('/',1)[1]
        pattern=(r'(?:由|从|将|把)\s*'+re.escape(old)+r'\s*(?:更正为|替换为|改为|修订为|改用)\s*'
                 +re.escape(issue['candidate'])+r'(?![A-Za-z0-9_])')
        protected=cfg.get('contract',{})
        pinned=key in protected.get('required',[]) or any(
            isinstance(keys,list) and key in keys for keys in protected.get('dependencies',{}).values())
        audit=dict(issue,round=state['rounds'],candidate_round=latest['round'],resolution='needs_review')
        if key not in local:
            state.setdefault('registry_audit',[]).append(audit)
            continue
        # A definition the agent already corrected takes precedence over a generated key.
        target_declared=(target in local and target in records and
                         records[target]['definition'].startswith(issue['declared']))
        if (cfg['mode']=='M0' and not pinned and not entry.get('approved') and
                issue['confirmed_in_evidence'] and (target not in records or target_declared) and
                re.search(pattern,reason) and not re.search(r'不应|不得|未将|没有|不能|不要|不宜|不再|建议|如果|是否|不把|未由|已撤销|未从|不从|并未',reason)):
            if not target_declared:
                corrected=dict(entry,revision=1,round=state['rounds'],reason=reason[:500],
                               origin='confirmed_field_correction',replaces=key)
                corrected.pop('needs_review',None)
                records[target]=corrected
                state['revisions'].append(dict(corrected,key=target))
            del records[key]
            audit.update(resolution='rekeyed',new_key=target)
        else:
            entry['needs_review']=dict(file=issue['file'],dictionary_label=issue['actual'],
                                       declared_label=issue['declared'],candidate=issue['candidate'])
        state.setdefault('registry_audit',[]).append(audit)
    latest['final_definitions']={k:v['revision'] for k,v in records.items()}
