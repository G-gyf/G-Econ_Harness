"""Offline menu routing and collection tests, without API calls."""
import sys,tempfile,shutil
from pathlib import Path
from unittest.mock import patch
import launcher as menu
import modules_runner as m
from dev04 import read,put
sys.path.insert(0,str(m.old.project/'02_EconHarness/src'))
import delivery,project
def mock(agent,args,k,d,log,r):
    assert project.catalog(d/'data')==m.read(m.ROOT/'manifest.json')
    assert set(m.files(d))=={'TASK.md','inputs.json','task.json'}|set(read(d/'inputs.json'))
    source=m.ROOT/'private'/k
    for f in source.iterdir():
        if f.suffix in ['.json','.csv']:shutil.copyfile(f,d/'output'/f.name)
    for f in ('analysis.py','requirements.txt','evidence.md'):
        (d/'output'/f).write_text('# offline fixture',encoding='utf8')
    delivery.inspect(d/'output',read(d/'task.json')['submission'])
    r['execution']='completed'
def test_all():
    assert m.select('1,T03-4，8')==['T01','T03','T04','T08']
    for bad in ['1,1','0','9','1-0','3-2','../bad']:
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
            assert s['subtotal']==90 and not s['missing'] and s['total']==None
        for k in ['pilot_v6','../forbidden']:
            with patch('builtins.input',side_effect=['1','3','2',k]):
                try:menu.launch()
                except ValueError:continue
                raise AssertionError(k)
    print('PASS: both levels, all adapters, output delivery, eight scores and original input hashes')
if __name__=='__main__':test_all()
