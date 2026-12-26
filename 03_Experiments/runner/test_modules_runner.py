"""Offline menu routing and collection tests, without API calls."""
import sys,tempfile,shutil
from pathlib import Path
from unittest.mock import patch
import launcher as menu
import modules_runner as m
from judge24 import REGULAR
from course8_grading import CURRENT
finalize = CURRENT.finalize
from dev04 import read,put
sys.path.insert(0,str(m.old.project/'02_EconHarness/src'))
import delivery,project,task_contract
def mock(agent,args,k,d,log,r):
    expected=m.read(m.ROOT/'manifest.json')
    if k=='T30':expected.update(m.read(m.ROOT/'private/batch30/daily.json'))
    assert project.catalog(d/'data')==expected
    assert set(m.files(d))=={'TASK.md','inputs.json','task.json'}|set(read(d/'inputs.json'))
    source=m.ROOT/'private'/k
    if k>='T17':
        source=m.ROOT/'private/batch30'/k/('linear01' if k in REGULAR else 'raw')
    elif k>='T09':
        source=m.ROOT/'private/batch16'/k/('raw' if k>='T15' else 'linear01')
    for f in source.iterdir():
        if f.suffix in ['.json','.csv']:shutil.copyfile(f,d/'output'/f.name)
    for f in ('analysis.py','requirements.txt','evidence.md'):
        (d/'output'/f).write_text('# offline fixture',encoding='utf8')
    if k=='T01':
        # The archived example predates the year-end listing filter.
        from gold_v2 import inputs
        from reference import process,fit,summary
        p=d/'output'
        a=read(p/'answer.json')
        raw=inputs(k,'end')
        t=process(raw,'linear01')
        raw.add_prefix('before_').join(t).reset_index().to_csv(p/'panel.csv',index=False)
        a['samples'][0]['n']=len(t)
        a['results']=[dict(**fit(t),summary=summary(t))]
        a['operations'][-1]['method']='linear01'
        put(p/'answer.json',a)
    if 'T02'<=k<='T06':
        # Historical examples omit the current year-end listing filter.
        from gold_v2 import values
        p=d/'output'
        a=read(p/'answer.json')
        t,res=values(k,'na' if k=='T06' else 'end','linear01')
        t.to_csv(p/'evidence.csv',index=False)
        a['results']=[res]
        a['samples'][0]['n']=len(t)
        for op in a['operations']:
            if op.get('type')=='outliers':
                op.update(method='linear01',bounds={c:[float(t[c].min()),float(t[c].max())] for c in op['columns']})
        put(p/'answer.json',a)
    if k in m.market27.IDS:
        p=d/'output'
        source=m.ROOT/'private/market27'/k
        shutil.copyfile(source/'evidence.csv',p/'evidence.csv')
        a=read(p/'answer.json')
        a['results']=[read(source/'results.json')]
        a['samples'][0]['n']=len((p/'evidence.csv').read_text('utf8').splitlines())-1
        for entry in a['sources']:
            if entry['file']=='TRD_Mnth.csv':
                entry['fields']=sorted(set(entry['fields'])|set(m.market27.FIELDS[int(k[1:])]))
        put(p/'answer.json',a)
    delivery.inspect(d/'output',read(d/'task.json')['submission'])
    if k>='T17':
        text=(d/'TASK.md').read_text(encoding='utf8')
        if k not in m.market27.IDS:assert text==(m.ROOT/'private/batch30'/k/'question.md').read_text(encoding='utf8')
        rules=task_contract.compile_public(text)
        assert rules['scalars']==m.tasks[k][4] and rules['columns']==m.tasks[k][2]+m.tasks[k][3]
        task_contract.check_public(read(d/'output/answer.json'),d/'output',rules)
    r['execution']='completed'
def test_all():
    assert m.select('1,T03-4，8')==['T01','T03','T04','T08']
    assert m.select('ALL')==[f'T{i:02}' for i in range(1,31)]
    assert m.select('17-24,25-T30')==m.select('ALL')[16:]
    for bad in ['1,1','0','31','1-0','3-2','../bad']:
        try:m.select(bad)
        except ValueError:continue
        raise AssertionError(bad)
    assert m.hashes()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for i,agent in enumerate(('DeepSeek','WorkBuddy','EconHarness'),1):
            with patch('builtins.input',side_effect=['1',str(i),'2','dry','1,6-7']),patch.object(menu.dsh,'run') as head,patch.object(menu.econ,'main') as econ:
                menu.launch()
                if i==3:econ.assert_called_once_with('prepare',['Q01','Q06','Q07'],'dry')
                else:head.assert_called_once_with(agent,'dry',['Q01','Q06','Q07'],'prepare',None)
            with patch('builtins.input',side_effect=['2',str(i),'2','dry','T01,8']),patch.object(m,'BASE',root):
                menu.launch()
                assert (root/'exports/Course8'/agent/'dry/T08/task.json').exists()
        home=root/'run'
        home.mkdir()
        for k in m.tasks:
            m.run_one(k,home,'offline',None,mock)
            s=read(home/k/'objective.json')
            assert s['version']==m.VERSION and not s['missing'] and s['total'] is None
            assert s['status']=='draft', (k,s.get('pending'))
            assert s['maximum']==90
            full=finalize(s,[1,3,3])
            assert 0<full['total']<=100
            assert abs(full['total']-100)<1e-6,(k,full)
        for k in ['pilot_v6','../forbidden']:
            with patch('builtins.input',side_effect=['1','3','2',k]):
                try:menu.launch()
                except ValueError:continue
                raise AssertionError(k)
    print('PASS: both levels, all adapters, output delivery, thirty scores and original input hashes')
if __name__=='__main__':test_all()

