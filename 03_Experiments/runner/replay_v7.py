"""Read-only regression checks for the frozen H1.6.1 run. No model or script execution."""
import csv
import json
import sys
from pathlib import Path
from usage_cost import summarize_usage

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'02_EconHarness/src'))
import model
import quality
import units


def read(path):
    return path.read_text('utf-8-sig')


def replay():
    base=HERE.parent/'reports/compact/EconHarness/validation_v5'
    tasks=ROOT/'03_Experiments/results/Compact/EconHarness'/base.name
    rows=list(csv.DictReader(read(base/'summary.csv').splitlines()))
    if len(rows)!=100 or len({row['id'] for row in rows})!=100:
        raise ValueError('expected full, unique validation_v5')
    recovered=[]
    accepted=errors=total=candidates=0
    conflicts=[]
    mappings=[]
    hinted=[]
    usage=[]
    for row in rows:
        q=row['id']
        trace=json.loads(read(base/f'{q}.trace.json'))
        usage.extend(trace['usage'])
        for line in read(base/f'{q}.responses.jsonl').splitlines():
            event=json.loads(line)
            total+=1
            label=f"{q}.{event['round']}"
            text=event['content']
            diag={}
            try:
                if event['finish_reason']=='length':
                    raise model.ProtocolError('truncated')
                action=model.parse_action(text,diag)
            except model.ProtocolError:
                if 'error' not in event:
                    raise ValueError('lost previously accepted action '+label)
                errors+=1
                continue
            # Check the original JSON prefix, including every code character.
            expected,_=json.JSONDecoder().raw_decode(text[text.index('{'):])
            if json.dumps(expected,sort_keys=True)!=json.dumps(action,sort_keys=True):
                raise ValueError('changed action '+label)
            if 'error' in event:
                if diag.get('cleanup')!='dsml_empty_params':
                    raise ValueError('unexpected recovery '+label)
                recovered.append(label)
            else:
                accepted+=1
        notes=json.loads(read(base/f'{q}.dictionary.json'))
        task=read(tasks/q/'TASK.md')
        if units.hints(notes,task=task):
            hinted.append(q)
        for manifest in sorted((base/f'{q}.candidates').glob('*.json')):
            path=manifest.with_suffix('')
            code=read(path/'analysis.py')
            evidence=read(path/'evidence.md')
            candidates+=1
            label=q+'.'+path.name
            checks=quality.definition_checks(notes,task,code,evidence)
            for item in checks.get('dictionary_vs_evidence',[]):
                mappings.append([label,*item])
            for key,info in units.review(notes,quality.field_literals(code),evidence).items():
                if 'conflict' in info:
                    conflicts.append([label,key,info['conflict']])
    if (total,accepted)!=(877,821) or not {'Q99.7','Q99.8','Q99.9'}<=set(recovered):
        raise ValueError('response regression')
    if 'Q83' not in hinted or not any(x[:2]==['Q83.2','TRD_Mnth.txt/Msmvttl'] and x[2]['expected_multiplier']==1000 for x in conflicts):
        raise ValueError('unit regression')
    if any(x[0] in ('Q45.7','Q82.8','Q55.14') for x in mappings) or not any(
            x[0]=='Q55.7' and x[2]=='A001101000' for x in mappings):
        raise ValueError('dictionary regression')
    models={r['model'] for r in rows}
    return dict(batch=base.name,responses=total,unchanged=accepted,recovered=recovered,
                rejected=errors,candidates=candidates,unit_hint_tasks=hinted,field_conflicts=mappings,unit_conflicts=conflicts,
                usage_records=len(usage),usage=summarize_usage(usage,models.pop() if len(models)==1 else None))


if __name__=='__main__':
    print(json.dumps(replay(),ensure_ascii=False,indent=2))
