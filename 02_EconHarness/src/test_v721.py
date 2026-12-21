"""Offline checks for prompt routing, reversible compaction and early exploration."""
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import core
import data_tools
import model
from project import save


class LeanRequests(unittest.TestCase):
    def test_contextual_instructions(self):
        agent=model.DeepSeek.__new__(model.DeepSeek)
        agent.actions=True
        agent.usage=[]
        agent.chat=Mock(return_value=('{"action":"finish"}','stop',None))
        for ctx,expected in [
            ({},[]),
            (dict(datasets={'panel':0}),['tables']),
            (dict(last_trial=2),['patch_code']),
            (dict(last_trial=3,candidate_rounds=[3]),['patch_code','restore_code'])]:
            agent(ctx,60)
            prompt,user,_=agent.chat.call_args.args
            self.assertEqual(prompt,model.system_prompt())
            self.assertIn('仅登记新增或变更项',prompt)
            self.assertNotIn('step_hints',ctx)
            for text in ('tables','patch_code','restore_code'):
                self.assertEqual(text in user,text in expected)
                self.assertNotIn(text,prompt)

    def test_visible_matching_result(self):
        s={}
        step=dict(tool='headers',args={'file':'a.csv'})
        result=dict(level='PASS',columns=['amount'],cache_hit=True)
        data_tools.remember(s,step,result)
        recent=[('0',result)]
        ctx=dict(history=[dict(step,action='call_tool',result=recent)],
                 recent=recent,observations=data_tools.summary(s))
        original=deepcopy(ctx)
        sent=json.loads(model.payload(ctx))
        self.assertFalse(sent['observations'])
        self.assertNotIn('result',sent['history'][0])
        self.assertEqual(sent['recent'][0][1]['columns'],['amount'])
        self.assertEqual(ctx,original)
        ctx['history']=[]
        self.assertEqual(json.loads(model.payload(ctx))['observations'],ctx['observations'])

    def test_keep_mismatch_warning_and_failure(self):
        s={}
        step=dict(id='x',tool='profile',args={'file':'x.csv'})
        data_tools.remember(s,step,dict(level='PASS',rows=1))
        facts=data_tools.summary(s)
        for file,level,rows,expected in [('x.csv','PASS',1,{}),('x.csv','PASS',2,facts),
                                        ('y.csv','PASS',1,facts),('x.csv','WARN',1,facts),
                                        ('x.csv','FAIL',1,facts),('x.csv','PASS',True,facts)]:
            entry=dict(action='execute_plan',steps=[dict(step,args={'file':file})],
                       result=[['x',dict(level=level,rows=rows)],dict(level='FAIL',message='error')])
            sent=json.loads(model.payload(dict(history=[entry],observations=facts)))
            self.assertEqual(sent['observations'],expected)
            self.assertEqual(sent['history'],[entry])

    def test_progress_without_forcing_submission(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            src=base/'task'
            (src/'data').mkdir(parents=True)
            (src/'data/sample.csv').write_text('x\n2\n4\n6\n')
            (src/'TASK.md').write_text('mean')
            save(src/'task.json',{'submission':{'outputs':['output/detail.csv']}})
            actions=iter([dict(action='run_code',code='print("x")'),
                          dict(action='run_code',code='print("check units")'),
                          dict(action='report_blocker',reason='missing definition')])
            seen=[]
            def agent(ctx,left):
                seen.append(deepcopy(ctx))
                return next(actions)
            run=core.start(src,base,agent)
            self.assertIn('全精度',seen[0]['export_hint'])
            self.assertFalse(seen[0].get('progress_hint'))
            self.assertIn('复用已有输出',seen[1]['progress_hint'])
            self.assertEqual(seen[1]['last_trial'],1)
            self.assertEqual(seen[2]['last_trial'],2)
            self.assertFalse(seen[2]['candidate_rounds'])
            self.assertEqual(core.read(run/'state.json')['status'],'blocked')
