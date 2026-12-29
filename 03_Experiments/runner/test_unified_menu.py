"""No live model calls. Exercise the operator menu in an isolated results tree."""
import tempfile,subprocess
from pathlib import Path
from unittest.mock import patch
import unified_menu as menu, course8_resume as c, workbuddy

def choose(*answers):
    with patch('builtins.input',side_effect=answers):menu.launch()

def test():
    for key, (name, _) in menu.PRESETS.items():
        with patch.object(menu,'frozen_pilot') as preset:
            choose('2','3','F',key)
            choose('2','3','1',name)
            assert preset.call_count == 2
            preset.assert_called_with(name)
    with patch.object(menu,'frozen_pilot') as preset:
        choose('2','3','91')
        choose('2','3','1','pilot_91')
        assert preset.call_count==2 and all(c.args==('pilot_91',) for c in preset.call_args_list)
    with patch.object(menu,'frozen_pilot') as preset:
        choose('2','3','92')
        choose('2','3','1','pilot_92')
        assert preset.call_count==2 and all(c.args==('pilot_92',) for c in preset.call_args_list)
    with patch.object(menu,'frozen_pilot') as preset:
        choose('2','3','93')
        choose('2','3','1','pilot_93')
        assert preset.call_count==2 and all(c.args==('pilot_93',) for c in preset.call_args_list)
    with patch.object(menu,'frozen_pilot') as preset:
        choose('2','3','94')
        choose('2','3','1','pilot_94')
        assert preset.call_count==2 and all(c.args==('pilot_94',) for c in preset.call_args_list)
    with patch.object(menu,'pilot9') as preset:
        choose('2','3','9')
        choose('2','3','1','pilot_9')
        assert preset.call_count==2
    with patch.object(menu.launcher,'first') as first,patch.object(menu.launcher,'maintenance') as old:
        choose('1','1','2','demo','1')
        first.assert_called_once_with('DeepSeek','demo','1','prepare')
        choose('0')
        old.assert_called_once()
    with patch.object(c.m,'launch') as other:
        for action in ('2','3','4'):
            name=[] if action=='4' else ['demo']
            choose('2','3',action,*name)
            other.assert_called_with('EconHarness','' if action=='4' else 'demo',action)
    seen=[]
    def run(k,home,agent,args):
        seen.append(k)
        d=home/k
        d.mkdir()
        rec=dict(agent=agent,id=k,execution='completed')
        if k=='T10':
            rec.update(execution='failed',failure_type='network')
            assert c.reason(k,dict(execution='timeout'),d) is None
        c.put(d/'run.json',rec)
        return rec
    with tempfile.TemporaryDirectory() as tmp,patch.object(c,'RESULTS',Path(tmp)),patch.object(c.m,'hashes',return_value={}),patch.object(c.m,'prepare'),patch.object(c.m,'run_one',side_effect=run),patch.object(workbuddy,'preflight'):
        for name,mode in [('test_1','1'),('test_2','2')]:
            home=Path(tmp)/'WorkBuddy'/name
            prefix=('2','2','1',name)
            choose(*prefix,'9-11','')
            assert not home.exists()
            seen.clear()
            choose(*prefix,'9-11','RUN')
            assert seen==['T09','T10','T11']
            batch=c.m.read(home/'batch.json')
            batch['ids'].append('T12')
            batch['contracts']['T12']=c.versions.contract('T12')
            c.put(home/'batch.json',batch)
            seen.clear()
            choose(*prefix,mode,'')
            assert not seen and not (home/'attempts').exists()
            choose(*prefix,mode,'RUN')
            assert seen==(['T10','T12'] if mode=='1' else ['T12'])
            assert (home/'attempts/T10/001/run.json').exists()==(mode=='1')
            c.put(home/'T10/run.json',dict(agent='WorkBuddy',id='T10',execution='running'))
            seen.clear()
            choose(*prefix)
            assert not seen
    print('PASS unified menu')
if __name__=='__main__':test()
