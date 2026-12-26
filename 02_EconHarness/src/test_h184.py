"""Public contract and verified recovery, using only synthetic inputs."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import core,delivery,completion,task_contract
from project import save

TEXT="""# Q42　独立示例
results[0] 字段为 mean。提交结果对象。samples[0].n 为明细行数。
detail.csv 列为 id, before_x, x。模型代码 mean。
ROA 记 roa，end 表示期末资产分母，average 表示两期平均。
type=outliers，raw 表示原值。artifacts 填证据文件名数组。
"""
SPEC=dict(schema=dict(required=['task_id','results','samples','models']),outputs=['output/detail.csv'])
CODE="""from __future__ import annotations
from pathlib import Path
import csv
with Path('data/x.csv').open() as f:
    x=float(next(csv.DictReader(f))['x'])
meta={'samples':[{'n':1}],'models':[{'estimator':'mean'}],'operations':[{'type':'outliers','method':'raw','columns':['x']}]}
export_result(meta, {'mean':x}, 'Observed x', {'detail.csv':[{'id':'01','before_x':x,'x':x}]})
"""
def run(code=CODE,**kw):return dict(action='run_code',code=code,**kw)

class Delivery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)
        (self.p/'data').mkdir()
        (self.p/'data/x.csv').write_text('x\n3\n')
        (self.p/'TASK.md').write_text(TEXT,'utf8')
        save(self.p/'task.json',dict(submission=SPEC))
        self.spec=dict(SPEC,public_checks=task_contract.compile_public(TEXT,dict(submission=SPEC)))
        self.a=dict(task_id='Q42',results=[dict(mean=3)],models=[dict(estimator='mean')],
                    samples=[dict(n=1)],artifacts=['detail.csv'])
        (self.p/'detail.csv').write_text('id,before_x,x\n01,3,3\n')
        (self.p/'analysis.py').write_text('pass')
        (self.p/'evidence.md').write_text('ok')

    def check(self,**changes):
        save(self.p/'answer.json',dict(self.a,**changes))
        return delivery.inspect(self.p,self.spec)

    def start(self,actions,**kwargs):
        return core.start(self.p,self.p/'runs',core.scripted(actions),**kwargs)

    def test_validation(self):
        self.check()
        for changes in [dict(task_id='Q43'),dict(results=[[3]]),dict(results=[dict(mean=None)]),
                dict(artifacts=['missing.csv']),dict(artifacts=['../detail.csv']),
                dict(operations=[dict(type='outliers',method='none',columns=[])]),
                dict(variables=[dict(name='roa',definition='end：核对分母')]),
                dict(variables=[dict(name='roa',definition='净利润除以期末或平均总资产')])]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.check(**changes)
        self.check(variables=[dict(name='roa',definition='average',detail='两期平均资产')])
        self.check(variables=[dict(name='roa',definition='净利润/季度总资产中位数')])
        self.check(operations=[dict(type='outliers',method='robust_custom',columns=['x'])])

    def test_false_raw(self):
        (self.p/'detail.csv').write_text('id,before_x,x\n01,8,3\n')
        with self.assertRaisesRegex(ValueError,'raw'):
            self.check(operations=[dict(type='outliers',method='raw',columns=['x'])])

    def test_portable_export(self):
        path=self.start([run(),dict(action='finish')],replay=True)
        self.assertEqual(core.read(path/'state.json')['status'],'checked')
        self.assertEqual(core.read(path/'output/answer.json')['task_id'],'Q42')
        self.assertEqual(core.read(path/'replay-2/output/answer.json')['results'],[{'mean':3}])
        self.assertEqual((path/'output/detail.csv').read_bytes(),(path/'replay-2/output/detail.csv').read_bytes())
        self.assertIn('def export_result(', (path/'output/analysis.py').read_text('utf8'))

    def test_conflicting_id(self):
        code=CODE.replace("meta={","meta={'task_id':'Q41',")
        path=self.start([run(code),dict(action='report_blocker')])
        self.assertNotIn('candidate',core.read(path/'state.json'))
        self.assertFalse((path/'output/answer.json').exists())

    def test_declared_code_roundtrip(self):
        text='end：当年净利润除以年末总资产'
        code=CODE.replace("meta={","meta={'variables':[{'name':'roa','definition':"+repr(text)+"}],")
        path=self.start([run(code),dict(action='finish')],replay=True)
        for folder in (path,path/'replay-2'):
            v=core.read(folder/'output/answer.json')['variables'][0]
            self.assertEqual(v,dict(name='roa',definition='end',detail=text))

    def test_ambiguous_code_not_rewritten(self):
        import result_export
        for text in ('end：净利润/年末与上年末平均总资产','end：可能用年末总资产，净利润','净利润除以同年总资产',
                     'average：净利润/平均收入','end：净利润/年末资产总计或平均数'):
            save(self.p/'answer.json',dict(variables=[dict(name='roa',definition=text)]))
            before=(self.p/'answer.json').read_bytes()
            result_export._split_declared_codes(self.p)
            self.assertEqual(before,(self.p/'answer.json').read_bytes())
        (self.p/'answer.json').write_text('{"x":1,"x":2}')
        result_export._split_declared_codes(self.p)
        self.assertEqual((self.p/'answer.json').read_text(),'{"x":1,"x":2}')

    def test_earlier_candidate_survives(self):
        bad=CODE.replace("'method':'raw'","'method':'none'")
        path=self.start([run(),run(bad),dict(action='finish'),dict(action='report_blocker',reason='invalid method')])
        s=core.read(path/'state.json')
        self.assertEqual(s['candidate_rounds'],[1])
        self.assertEqual(s['status'],'blocked')
        self.assertEqual(s['recovery']['status'],'needs_review')
        self.assertEqual(s['recovery']['round'],1)
        self.assertFalse((path/'candidate-2.json').exists())
        self.assertFalse((path/'artifacts.json').exists())
        (path/'trial-1/output/detail.csv').write_text('changed')
        self.assertIsNone(completion.recovery(path,s))
        with self.assertRaises(ValueError):completion.expand(path,s,dict(action='restore_code',base=1))

    def test_restore_rechecks(self):
        path=self.start([run(),run('raise ValueError("bad")'),
                         dict(action='restore_code',base=1),dict(action='finish')])
        state=core.read(path/'state.json')
        self.assertEqual(state['status'],'checked')
        self.assertEqual(state['candidate_rounds'],[1,3])
        self.assertEqual((path/'trial-1/output/analysis.py').read_bytes(),(path/'output/analysis.py').read_bytes())

    def test_hard_audit_is_not_a_candidate(self):
        with patch('auto_audit.candidate',return_value=[dict(check='tails',result=dict(level='FAIL'))]):
            path=self.start([run(),dict(action='finish'),dict(action='report_blocker')])
        state=core.read(path/'state.json')
        self.assertNotIn('candidate',state)
        self.assertFalse((path/'candidate-1.json').exists())
        self.assertFalse(state['completion_review']['ready'])

    def test_repeated_program(self):
        path=self.start([run(),run(),run(),run()])
        state=core.read(path/'state.json')
        self.assertEqual(state['status'],'stalled')
        self.assertEqual(state['recovery']['round'],1)
        self.assertFalse((path/'trial-2').exists())

    def test_repeated_invalid_delivery(self):
        bad=CODE.replace("'method':'raw'","'method':'none'")
        path=self.start([run(bad+f'\n# change {i}') for i in range(3)])
        state=core.read(path/'state.json')
        self.assertEqual(state['status'],'stalled')
        self.assertNotIn('candidate',state)
        self.assertIn('method',str(state['unresolved_cause']))
