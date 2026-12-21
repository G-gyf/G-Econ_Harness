"""Read-only V5 / V7 diagnostics: grade archived files, never execute candidate code."""
import json
import shutil
import sys
import tempfile
import statistics
from pathlib import Path
from run import p,root,get,grade_output,digest

sys.path.insert(0,str(root/'harness'))
import quality
import completion
import research

BASE=p/'reports/compact/EconHarness'
V5=BASE/'validation_v5'
V7=BASE/'pilot_v7'


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def ids(home):
    return sorted((f.stem for f in home.glob('Q*.json') if f.stem[1:].isdigit()),key=lambda s:int(s[1:]))


def inspect_batch(home):
    results={}
    alerts={}
    zero=[]
    risk=[]
    for q in ids(home):
        row=get(home/f'{q}.json')
        state=get(home/f'{q}.state.json')
        trace=get(home/f'{q}.trace.json')
        events=trace['events']
        task=(root/'exports/Compact/EconHarness'/home.name/q/'TASK.md').read_text('utf8')
        notes=get(home/f'{q}.dictionary.json')
        candidates=[]
        for n in state.get('candidate_rounds',[]):
            parent=home/f'{q}.candidates'
            folder=parent/str(n)
            meta=get(parent/f'{n}.json')
            require(meta['artifacts']=={f.name:digest(f) for f in folder.iterdir()},f'{q}/{n} artifacts changed')
            # grade_output expects the path to be named output for supplementary tables.
            with tempfile.TemporaryDirectory() as tmp:
                dest=Path(tmp)/'output'
                shutil.copytree(folder,dest)
                grade=grade_output(q,dest)
            candidates.append(not any(grade[k] for k in ('wrong','format','missing')))
            text=(folder/'evidence.md').read_text('utf-8-sig')
            if quality.inspect(folder)[0]:
                zero.append(f'{q}.{n}')
            if completion.frequency_claim(task,text):
                risk.append(f'{q}.{n}')
            if n==state['candidate_rounds'][-1]:
                refs=quality.field_literals((folder/'analysis.py').read_text('utf8'))
                conflicts=research.dictionary_conflicts(state,notes,refs,text)
                if conflicts:
                    reason=next((e['reason'] for e in events if e['event']=='revision_reason'),'')
                    state['lineage'][-1]['registry_conflicts']=conflicts
                    research.reconcile(state,get(home/f'{q}.config.json'),reason)
                    alerts[q]=state.get('registry_audit',[])
        rounds=state.get('candidate_rounds',[])
        post=[e for e in events if rounds and e['round']>rounds[0]]
        times=[e['duration'] for e in post if e['event']=='response']
        post_tokens=sum(e['tokens'] for e in post if e['event']=='response')
        require(sum(e['tokens'] for e in events if e['event']=='response')==row['totalTokens'],q+' token mismatch')
        results[q]=dict(accepted=row['status']=='auto_ok',first=candidates[0] if candidates else None,
            candidates=len(candidates),seconds=row['seconds'],after=row.get('after_candidate_s'),
            requests=len(times),post_model=sum(times),post_tokens=post_tokens,totalTokens=row.get('totalTokens'),
            inspections=sum(e['event']=='step' and e['tool']=='inspect_result' for e in post),
            setup=row.get('setup_s'),cold=row.get('raw_rows_s'),hot=row.get('cached_rows_s'))
    return results,dict(registry=alerts,zero=zero,frequency=risk)


def metrics(rows):
    valid=[r for r in rows if r['first'] is not None]
    result=dict(n=len(rows),with_candidate=len(valid),first_pass=sum(r['first'] for r in valid),
        passed=sum(r['accepted'] for r in rows),one_request_after=sum(r['requests']==1 for r in valid),
        median_after_s=statistics.median(r['after'] for r in valid))
    for key in ('seconds','after','requests','post_model','post_tokens','inspections','totalTokens','candidates','setup','cold','hot'):
        result[key]=round(sum(r[key] or 0 for r in rows),3)
    return result


def replay():
    old,old_check=inspect_batch(V5)
    new,new_check=inspect_batch(V7)
    require(len(old)==100 and len(new)==12,'incomplete baseline')
    for q in new:
        path=root/'exports/Compact/EconHarness'
        for name in ('task.json','TASK.md'):
            require(digest(path/V5.name/q/name)==digest(path/V7.name/q/name),q+' task drift')
    common=[q for q in new if old[q]['first'] is not None and new[q]['first'] is not None]
    require(len(common)==11,'unexpected cohort')
    require('Q83.3' not in new_check['zero'] and 'Q71.6' in new_check['frequency'],'quality regression')
    require(not any(a.startswith('Q71.') for a in old_check['frequency']),'flagged sensitivity analysis')
    require(any(e['resolution']=='rekeyed' and e['new_key']=='variable/C001000000'
                for e in new_check['registry'].get('Q41',[])),'registry regression')
    for q,field in [('Q41','C001000000'),('Q55','A001000000')]:
        notes=get(V7/f'{q}.dictionary.json')
        task=(root/'exports/Compact/EconHarness'/V7.name/q/'TASK.md').read_text('utf8')
        require(any(k==field for _,k,_ in quality.matches(notes,task)),'missing dictionary candidate '+q)
    return dict(v5_all=metrics(old.values()),v7_pilot=metrics(new.values()),
                paired={label:metrics([data[q] for q in common]) for label,data in [('v5',old),('v7',new)]},
                checks={'v5':old_check,'v7':new_check})


if __name__=='__main__':
    print(json.dumps(replay(),ensure_ascii=False,indent=2))
