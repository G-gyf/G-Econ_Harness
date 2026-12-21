"""Offline Level 1 diagnostics. No historical code execution or edits to scores."""
import csv
import shutil
import statistics as stats
import sys
import tempfile
from pathlib import Path

from run import root,p,get,digest,grade_output
import alignment

sys.path.insert(0,str(root/'harness'))
import completion
import research
import table_review


def ensure(test,message):
    if not test:
        raise ValueError(message)


def recompute(out):
    with (out/'panel.csv').open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    with (out/'stats.csv').open(encoding='utf-8-sig',newline='') as f:
        variables=[r['variable'] for r in csv.DictReader(f)]
    with (out/'stats.csv').open('w',encoding='utf8',newline='') as f:
        writer=csv.writer(f)
        writer.writerow('variable count mean sd min p25 median p75 max'.split())
        for key in variables:
            x=[float(row[key]) for row in rows if row[key]]
            writer.writerow([key,len(x),stats.mean(x),stats.stdev(x),min(x),
                             *stats.quantiles(x,n=4,method='inclusive'),max(x)])
    return len(rows)


def main():
    home=alignment.ECON/'validation_v6'
    base=root/'exports/Compact/EconHarness'
    records=alignment.baseline(home,get(alignment.REPORT/'plan.json'))
    flags={}
    observed=declared=0
    for q,row in records.items():
        task=base/home.name/q
        out=task/'output'
        result=grade_output(q,out)
        ensure(all(result[k]==row[k] for k in ('wrong','format','missing')),q+' grading changed')
        state=get(home/(q+'.state.json'))
        last=state['lineage'][-1]
        ensure(all(digest(out/name)==sha for name,sha in last['artifacts'].items()),q+' artifact changed')
        obs=research.observed_fields(out,last.get('field_references',{}))
        observed+=bool(obs['references'] or obs['columns'])
        declared+=bool(state.get('research'))
        check=table_review.check(out,(task/'TASK.md').read_text('utf8'),(out/'analysis.py').read_text('utf8'))
        if check:
            flags[q]=check
    print('Regraded',len(records),'original submissions. Explicit registries',declared,
          'runs with field references or table headers',observed)
    print('CSV alerts',list(flags))
    ensure(flags['Q100']['stats.csv']['differences']==16,'Q100 precision regression')
    for name,expected in [('pilot_v7',True),('validation_v5',False),('validation_v6',False)]:
        task=base/name/'Q71'
        signal=completion.frequency_claim((task/'TASK.md').read_text('utf8'),
                                          (task/'output/evidence.md').read_text('utf8'))
        ensure(bool(signal)==expected,name+' Q71 frequency regression')
    print('Q71 frequency check passed across three batches')
    with tempfile.TemporaryDirectory() as tmp:
        task=base/home.name/'Q100'
        out=shutil.copytree(task/'output',Path(tmp)/'output')
        ensure(grade_output('Q100',out)['wrong']==['output/stats.csv'],'unexpected baseline')
        count=recompute(out)
        result=grade_output('Q100',out)
        ensure(not any(result[k] for k in ('wrong','missing','format')),'full precision failed')
        ensure(not table_review.check(out,(task/'TASK.md').read_text('utf8'),''),
               'corrected statistics still disagree')
        print('Q100 temporary stats.csv recomputed from',count,'rows passed. Historical grade unchanged.')


if __name__=='__main__':
    main()
