"""Offline regressions for routing, provenance and strict action recovery."""
import json
import tempfile
import unittest
from pathlib import Path
import pandas as pd

import auto_audit as audit
import core
import model
from project import save


class Routing(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.p=self.base/'task'
        (self.p/'data').mkdir(parents=True)
        (self.p/'TASK.md').write_text('研究企业年度数据','utf8')
        (self.p/'data/history.csv').write_text('证券代码,企业ID,年份\n001,a,2018\n001,a,2019\n002,b,2019\n','utf8')
        save(self.p/'task.json',{'submission':{}})

    def test_candidate_and_correction(self):
        answer=dict(entity_key=dict(type='stock_code'),sources=[dict(file='history.csv')],
            variables=[dict(name='x',lag='t-(t-1)',definition='field')],
            operations=[dict(type='outliers',method='linear01',columns=['x'])],
            samples=[dict(n=2)],artifacts=['details.csv'],
            results=[dict(summary=dict(x=dict(count=2)))])
        def program(raw):
            csv='firm_id,year,before_x,x\n001,2019,0,'+raw+'\n002,2019,100,99\n'
            return dict(action='run_code',reason='修正边界',code=f"""from pathlib import Path
Path('output/details.csv').write_text({csv!r},encoding='utf8')
Path('output/answer.json').write_text({json.dumps(answer)!r},encoding='utf8')
Path('output/evidence.md').write_text('history.csv',encoding='utf8')
""")
        actions=iter([program('0'),dict(action='finish'),program('1'),
                      dict(action='call_tool',tool='read_fact',args=dict(key='table/details.csv',revision=1)),
                      dict(action='finish')])
        contexts=[]
        def scripted(ctx,left):
            contexts.append(ctx)
            return next(actions)
        root=core.start(self.p,self.base/'runs',scripted)
        self.assertFalse(contexts[1]['completion_review']['ready'])
        self.assertTrue(contexts[3]['completion_review']['ready'])
        self.assertEqual(contexts[4]['recent'][0][1]['fact']['revision'],1)
        state=core.read(root/'state.json')
        self.assertEqual(state['status'],'checked')
        memory=core.read(root/'research.json')
        self.assertEqual(memory['auto_memory']['table/details.csv']['revision'],2)
        self.assertEqual(memory['auto_memory']['variables/x']['origin'],'submitted')
        self.assertFalse(memory['current'])
        checks=memory['automatic_checks']
        self.assertEqual([x['result']['level'] for x in checks if x['check']=='tails'],['FAIL','PASS'])
        self.assertEqual(next(x['result'] for x in checks if x['check']=='identity')['counts']['unavailable_history'],1)

    def test_automatic_tool_checks(self):
        (self.p/'data/values.csv').write_text('stock,year,x\na,2021,100\na,2022,105\na,2024,200\n')
        plan=[dict(tool='load_dataset',args=dict(file='values.csv',name='base')),
              dict(tool='panel_change',args=dict(name='g',source='base',variable='growth',method='growth',
                periods=1,year='year',column='x',entity=['stock'],missing='na',zero='na')),
              dict(tool='winsorize',args=dict(name='w',source='g',columns=['x'],by=[],lower=.1,upper=.9)),
              dict(tool='describe_table',args=dict(name='d',source='w',columns=['x','growth'],by=[],ddof=1))]
        p=core.start(self.p,self.base/'runs',core.scripted([dict(action='execute_plan',steps=plan),
                     dict(action='report_blocker',reason='test stop')]))
        data=core.read(p/'research.json')
        events=data['automatic_checks']
        self.assertEqual([e['check'] for e in events],['time_keys','tails','summary'])
        self.assertEqual(events[0]['result']['missing_year'],2)
        self.assertEqual(events[2]['result']['common']['rows'],1)
        self.assertEqual(data['auto_memory']['formula/growth']['origin'],'tool')

    def test_independent_time(self):
        df=pd.DataFrame(dict(x=[1,2],firm=['a','a'],year=[2000,2002]))
        check=audit._time_check(df,df.assign(y=[None,1]),
            dict(entity=['firm'],year='year',periods=1,method='lag',column='x',variable='y'))
        self.assertEqual(check['level'],'FAIL')

    def test_failed_parent(self):
        state=dict(rounds=1)
        audit.record(state,'tails',dict(level='FAIL'),dataset='bad')
        registry={'bad':dict(parents=[]),'child':dict(parents=['bad']),'ok':dict(parents=[])}
        with self.assertRaises(ValueError):
            audit.check_dependencies(state,['child'],registry)
        audit.check_dependencies(state,['ok'],registry)


class Recovery(unittest.TestCase):
    sep='</｜｜DSML｜｜ parameter>\n<｜｜DSML｜｜ parameter name='
    base=dict(action='run_code',code='print(1)')

    def test_exact_pair(self):
        for body in ['"stage":"calc","major":true}',
                     '"stage" string="true">calc'+self.sep+'"major" string="false">true']:
            diag={}
            parsed=model.parse_action(json.dumps(self.base)+self.sep+body+model.DSML_END,diag)
            self.assertEqual(parsed,dict(self.base,stage='calc',major=True))
            self.assertEqual(diag['cleanup'],'stage_metadata')

    def test_fail_closed(self):
        tail=self.sep+'"stage":"calc","major":false}'+model.DSML_END
        for raw in (json.dumps(dict(self.base,stage='x'))+tail,json.dumps(dict(self.base,major=True))+tail,
                    json.dumps(dict(self.base,code='x('))+tail,json.dumps(self.base)+tail[:-1],
                    json.dumps(self.base)+tail+'{}',json.dumps(self.base)+tail.replace('false','0')):
            with self.assertRaises(model.ProtocolError):
                model.parse_action(raw)

    def test_malformed_actions(self):
        for obj in [dict(action='run_code',code=None),dict(action='execute_plan',steps=[]),
                    dict(action='call_tool',tool='sample',args=[]),dict(self.base,major='false')]:
            with self.assertRaises(model.ProtocolError):
                model.parse_action(json.dumps(obj))
