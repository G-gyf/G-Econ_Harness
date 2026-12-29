"""Run controller through real collection with temporary model fixtures, never invoke a CLI."""
import tempfile,subprocess
from pathlib import Path
from unittest.mock import patch
import course8_resume as c,headless
m=c.m

def prepare(k,d):
    (d/'output').mkdir(parents=True)

def executor(agent,args,k,d,log,r):
    if k=='T01':raise subprocess.TimeoutExpired('mock',1)
    if k=='T02':r.update(execution='failed',exit_code=1);return
    if k=='T03':raise ValueError('mock')
    r['execution']='completed'
    if k=='T04':return
    (d/'output/answer.json').write_text('{' if k=='T05' else '{}','utf8')

def score(k,d):
    if k=='T06':raise ValueError('bad score')
    return dict(status='draft',subtotal=90,maximum=90,version=m.VERSION,format_score=3)

def test():
    with tempfile.TemporaryDirectory() as tmp,patch.object(c,'RESULTS',Path(tmp)),patch.object(m,'hashes',return_value={}),patch.object(headless,'preflight'),patch('builtins.input',return_value='RUN'),patch.object(m,'prepare',prepare),patch.object(m,'score',score):
        home=Path(tmp)/'DeepSeek'/'test'
        batch=dict(ids=m.select('1-7'),agent='DeepSeek',hashes={},version=m.VERSION)
        run=m.run_one
        with patch.object(m,'run_one',side_effect=lambda *a:run(*a,executor=executor)):
            c.execute(home,batch,batch['ids'],{},None)
        rows=m.read(home/'summary.json')['rows']
        assert [r['execution'] for r in rows[:4]]==['timeout','failed','error','no_answer']
        assert [r['grading'] for r in rows[4:]]==['invalid_answer','scoring_error','draft']
        assert (home/'T06/output/answer.json').read_bytes()==b'{}'
        assert not c.status('DeepSeek','test')[2]['reset']
        assert all(row['objective_pct']==0 for row in rows[:4])
        c.report(home,batch,regrade=True)
        assert len(list(home.glob('offline/*/summary.json')))==1
        assert m.read(home/'summary.json')['rows']==rows
        with patch.object(m,'run_one',side_effect=[ValueError('adapter'),dict(execution='completed')]) as fault:
            c.execute(home.parent/'ordinary',batch,batch['ids'][:2],{},None)
            assert fault.call_count==2
        with patch.object(m,'run_one',side_effect=m.BatchIntegrityError('inputs')) as fatal:
            try:c.execute(home.parent/'integrity',batch,batch['ids'],{},None)
            except m.BatchIntegrityError:pass
            else:raise AssertionError('integrity failure swallowed')
            assert fatal.call_count==1
        with patch.object(m,'run_one',return_value=dict(execution='failed',failure_type='network')) as fail:
            c.execute(home.parent/'network',batch,batch['ids'],{},None)
            assert fail.call_count==3
        with patch.object(m,'run_one',side_effect=KeyboardInterrupt) as stop:
            try:c.execute(home.parent/'stop',batch,batch['ids'],{},None)
            except KeyboardInterrupt:pass
            else:raise AssertionError('interrupt swallowed')
            assert stop.call_count==1
    print('PASS isolation, summary, regrade, circuit breaker, interrupt')
if __name__=='__main__':test()
