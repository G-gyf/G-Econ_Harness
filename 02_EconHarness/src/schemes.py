"""Project defaults, scheme overrides and versioned dependency manifests."""
import json,sqlite3
from pathlib import Path
from contextlib import contextmanager,closing

@contextmanager
def transaction(project):
    folder=Path(project).resolve(strict=True)/'.harness'
    if not folder.is_dir() or folder.resolve().parent!=folder.parent:
        raise ValueError('initialize or index the project first')
    with closing(sqlite3.connect(folder/'research.sqlite')) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS versions (id INTEGER PRIMARY KEY, payload TEXT)')
            row=db.execute('SELECT id,payload FROM versions ORDER BY id DESC LIMIT 1').fetchone()
            version,data=(row[0],json.loads(row[1])) if row else (0,dict(defaults={},schemes={},outputs={}))
            yield db,version,data

def effective(data,name):
    return data['defaults'] | data['schemes'].get(name,{})

def load(project,name):
    with transaction(project) as (_,version,data):
        return version,effective(data,name)

def previous_fields(project,name,inputs):
    # Only suggest a previous successful run in this scope with identical inputs.
    if not inputs:
        return {}
    with transaction(project) as (_,_,data):
        for run,item in reversed(data['outputs'].items()):
            if item['scheme']!=name or item.get('inputs')!=inputs:
                continue
            if any(r['status']!='unchanged' for r in item['files'].values()):
                continue
            obs=item.get('observed_fields',{})
            refs=list(obs.get('references',{}).items())[:6]
            cols=list(obs.get('columns',{}).items())[:3]
            if refs or cols:
                return dict(run=run,confirmed=False,references=dict(refs),
                            columns={k:v[:10] for k,v in cols})
    return {}


def commit(root,state,cfg):
    info=cfg.get('workspace')
    if not info:
        return
    name=info['scheme']
    with transaction(info['project']) as (db,version,data):
        if version!=info['version']:
            raise ValueError('project changed; restart from current version')
        scope=data['defaults'] if name=='@project' else data['schemes'].setdefault(name,{})
        # Historical revisions retain superseded keys, but only active keys are inherited.
        for item in state.get('revisions',[]):
            if item['key'] in state['research']:
                scope[item['key']]=state['research'][item['key']]
        current=effective(data,name)
        deps=cfg['contract'].get('dependencies',{})
        artifacts=state['lineage'][-1]['artifacts']
        if not set(deps)<=artifacts.keys():
            raise ValueError('missing declared artifacts')
        records={}
        for path,sha in artifacts.items():
            keys=deps.get(path)
            if keys is not None and (not isinstance(keys,list) or not set(keys)<=current.keys()):
                raise ValueError('unknown dependency for '+path)
            records[path]=dict(sha256=sha,explicit=keys is not None,
                definitions={k:current[k]['definition'] for k in (keys if keys is not None else current)})
        item=dict(scheme=name,files=records)
        obs=state['lineage'][-1].get('observed_fields')
        if obs and (obs['references'] or obs['columns']):
            item.update(observed_fields=obs,inputs=json.loads((root/'inputs.json').read_text('utf8')))
        data['outputs'][root.name]=item
        for item in data['outputs'].values():
            values=effective(data,item['scheme'])
            for record in item['files'].values():
                old=record['definitions']
                changed=[k for k,v in old.items() if values.get(k,{}).get('definition')!=v]
                if not record['explicit']:
                    changed+=sorted(values.keys()-old.keys())
                record['changed']=changed
                record['status']=('stale' if record['explicit'] else 'review') if changed else 'unchanged'
        db.execute('INSERT INTO versions(payload) VALUES (?)',(json.dumps(data,ensure_ascii=False),))
        state['project_version']=version+1

if __name__=='__main__':
    import sys
    with transaction(sys.argv[1]) as (_,version,data):
        print(json.dumps(dict(version=version,**data),ensure_ascii=False,indent=2))
