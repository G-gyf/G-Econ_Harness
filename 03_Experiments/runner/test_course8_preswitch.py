"""Pre-switch offline acceptance. No live adapters, no changes to saved batches."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from contextlib import redirect_stdout
import io
import course8_resume as c
import unified_menu
import headless
m=c.m

def reject(action):
    try:action()
    except ValueError:return
    raise AssertionError('version gate did not reject')

def main():
    assert m.VERSION=='course8-v2.9.4'
    active=m.hashes()
    assert {'judge29','judge291','judge292','judge293','judge294'} <= {Path(k).stem for k in active}
    calls=[]
    def adapter(agent,args,k,d,log,rec):
        calls.append(k)
        if calls.count(k)==1:
            if k=='T02':raise TimeoutError('deadline')
            if k=='T03':raise ConnectionError('mock')
            if k=='T04':raise ValueError('task')
            if k=='T07':raise KeyboardInterrupt
        rec.update(execution='completed')
        (d/'output/answer.json').write_text('{}',encoding='utf8')
    def scorer(k,d):
        if k=='T05':raise RuntimeError('scoring exception')
        return dict(status='draft',version=m.VERSION,task_id=k,maximum=90,subtotal=81)
    def prepare(k,d):(d/'output').mkdir(parents=True)
    run=m.run_one
    with TemporaryDirectory() as tmp,patch.object(c,'RESULTS',Path(tmp)),patch.object(m,'RESULTS',Path(tmp)),patch.object(m,'prepare',prepare),patch.object(m,'score',scorer),patch.object(headless,'preflight') as preflight,patch.object(m,'run_one',side_effect=lambda *a:run(*a,executor=adapter)),patch.object(m,'hashes',return_value={}):
        agent='DeepSeek'
        home=Path(tmp)/agent/'accept'
        ids=m.select('1-8')
        batch=c.versions.initialize(dict(agent=agent,ids=ids,version=m.VERSION,hashes={}))
        try:c.execute(home,batch,ids,{},None,confirmed=True)
        except KeyboardInterrupt:pass
        else:raise AssertionError('lost interrupt')
        assert calls==ids[:7]
        summary=m.read(home/'summary.json')
        assert summary['audit']['grading_error']==['T05'] and summary['all_tasks'] is None
        assert summary['rows'][5]['objective_pct']==90 and summary['rows'][7]['execution']=='not_started'
        plan=c.status(agent,home.name)[2]
        assert plan['skip']==['T01','T05','T06'] and plan['run']==['T08']
        assert dict(plan['reset'])==dict(T03='network')
        saved={k:c.inc.digest(home/k) for k in plan['skip']}
        c.resume(agent,home.name,False,confirmed=True)
        assert calls==ids and not (home/'attempts').exists()
        saved['T08']=c.inc.digest(home/'T08')
        # A score rule change cannot silently regrade, archive or invoke a model.
        old=m.read(home/'batch.json')
        before=preflight.call_count
        with patch.object(m,'hashes',return_value={'01_Benchmark/judge28.py':'different'}),patch.object(c.versions,'update') as rewrite:
            reject(lambda:c.resume(agent,home.name,True,confirmed=True))
            rewrite.assert_not_called()
        with patch.object(m,'VERSION','course8-v2.8'):
            reject(lambda:c.resume(agent,home.name,True,confirmed=True))
        assert preflight.call_count==before and m.read(home/'batch.json')==old and not (home/'attempts').exists()
        with patch('builtins.input',side_effect=['2','1','1','accept','3','RUN']):
            unified_menu.launch()
        assert calls==ids+['T03'],calls
        for k in dict(plan['reset']):
            assert (home/'attempts'/k/'001/attempt.json').exists()
        assert saved=={k:c.inc.digest(home/k) for k in saved}
        now=m.read(home/'summary.json')
        assert now['evaluated']==6 and now['review']==['T05','T07'] and not now['retry']
        c.resume(agent,home.name,True,confirmed=True)
        assert len(calls)==9
        assert now['execution_zeros']==['T02','T04'] and now['delivered_mean']==90 and now['mean']==60
        assert all(not (home/'attempts'/k).exists() for k in ('T02','T04','T07'))
        # Separate synthetic snapshots exercise risk lists and version mismatch.
        dest=home/'offline'/'snapshot'
        dest.mkdir(parents=True)
        for k in ids:
            gate=dict(columns={'cash':dict(level='minor')} if k=='T02' else {},
                      needs_review=k=='T03',limits={'beta':{'before':2,'after':1}} if k=='T01' else {})
            m.put(dest/(k+'.json'),dict(version='course8-v2.9.4',task_id=k,status='draft',
                  subtotal=81,maximum=90,process=dict(gate292=gate)))
        c.report(home,old,snapshot=dest)
        ss=m.read(dest/'reviewed_summary.json')
        assert ss['scoring_version']=='course8-v2.9.4' and abs(ss['mean']-450/7)<1e-8
        assert ss['audit']['limited']==['T01'] and ss['audit']['minor']==['T02']
        assert ss['audit']['needs_review']==['T03'] and ss['review']==['T07']
        op=dest/'T04.json'
        m.put(op,dict(m.read(op),version='course8-v2.8'))
        c.report(home,old,snapshot=dest)
        ss=m.read(dest/'reviewed_summary.json')
        assert ss['version_conflict'] and not ss['modules']
        assert all(ss[k] is None for k in ['mean','provisional_mean','all_tasks','scoring_version'])
        assert m.read(home/'summary.json')==now
        assert c.audit_info({'process':{'gate291':{'limits':{'a':{}},'review':['sample_sensitivity']}}})['limited']
        with patch.object(m,'score',return_value=dict(status='draft',version='course8-v2.8')):
            assert m.grade_saved('T01',home/'T01/output')['status']=='scoring_error'
    print('PASS pre-switch batch isolation, retry modes, archived attempts, scoring conflicts and audit tags')

if __name__=='__main__':main()

