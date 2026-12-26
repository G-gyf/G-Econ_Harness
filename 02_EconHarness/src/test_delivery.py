"""End-to-end fixtures use synthetic local input and no network."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import assets
import completion
import core
import delivery
import model
import quality
from project import save

PROGRAM = """import csv,json
from pathlib import Path
with Path('data/income.csv').open(encoding='utf8') as fp:
    xs=[int(r['x']) for r in csv.DictReader(fp) if r['x']]
Path('output/answer.json').write_text(json.dumps({'mean':sum(xs)/len(xs)}),'utf8')
Path('output/evidence.md').write_text('x, n='+str(len(xs)),'utf8')
"""


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        project=self.base/'项目'
        project.mkdir()
        (project/'income.csv').write_text('id,x\n1,2\n2,\n3,6\n','utf8')
        self.src=assets.pack(project,assets.index(project),['income.csv'],'计算 x 的均值，忽略空值。')
        self.runs=self.base/'runs'

    def run_task(self, actions, **options):
        return core.start(self.src,self.runs,core.scripted(actions),**options)

    def test_project_and_legacy_replay(self):
        original=core.read(self.src/'task.json')
        self.assertIsInstance(original['submission']['outputs'],dict)
        for spec in (original,{'submission':{'outputs':['output/answer.json','output/evidence.md','output/analysis.py']}}):
            save(self.src/'task.json',spec)
            root=self.run_task([dict(action='run_code',code=PROGRAM),dict(action='finish')],replay=True)
            self.assertEqual(core.read(root/'state.json')['status'],'checked')
            self.assertEqual(core.read(root/'replay-2/output/answer.json'),{'mean':4})
            self.assertEqual(core.read(self.src/'task.json'),spec)

    def test_missing_artifacts_cannot_finish(self):
        save(self.src/'task.json',dict(submission=dict(outputs=dict(tables=['output/a.csv'],figure='output/chart.png'))))
        root=self.run_task([dict(action='run_code',code=PROGRAM),dict(action='finish'),dict(action='report_blocker')])
        s=core.read(root/'state.json')
        self.assertEqual(s['status'],'blocked')
        self.assertFalse(s['completion_review']['ready'])
        self.assertNotIn('candidate',s)
        self.assertIn('chart.png',s['completion_review']['issues'][0])
        self.assertFalse((root/'artifacts.json').exists())

    def test_schema_and_paths(self):
        out=self.base/'output'
        out.mkdir()
        for name in ('analysis.py','evidence.md','plot.png'):
            (out/name).write_text('test','utf8')
        props=dict(n=dict(type='integer'),groups=dict(type='array',items=dict(type='string'),uniqueItems=True))
        spec=dict(schema=dict(required=list(props),properties=props,additionalProperties=False))
        for raw in ('{"n":false,"groups":[]}','{"n":2,"groups":["x","x"]}',
                    '{"n":1,"n":2,"groups":[]}', '{"n":2,"groups":[],"other":3}',
                    '{"n":2}', '{"n":NaN,"groups":[]}'):
            (out/'answer.json').write_text(raw,'utf8')
            with self.assertRaises(ValueError):
                delivery.inspect(out,spec)
        save(out/'answer.json',dict(n=2,groups=['b','a']))
        self.assertEqual(delivery.inspect(out,spec)['n'],2)
        for outputs in (['output/missing.csv'],dict(figure='output/plot.png'),dict(tables=['output/../output/answer.json'])):
            with self.assertRaises(ValueError):
                delivery.inspect(out,dict(spec,outputs=outputs))

    def test_revision_after_failed_edit(self):
        root=self.run_task([dict(action='run_code',code=PROGRAM),
                            dict(action='run_code',code='raise ValueError()'),
                            dict(action='run_code',code=PROGRAM.replace('sum(xs)/len(xs)','max(xs)'),reason='test'),
                            dict(action='restore_code',base=1,reason='recover mean'),dict(action='finish')])
        s=core.read(root/'state.json')
        self.assertEqual(s['candidate_rounds'],[1,3,4])
        self.assertEqual(s['candidate']['revision']['values']['mean'],['6','4.0'])
        self.assertEqual(s['candidate']['revision']['previous_round'],3)
        self.assertEqual(core.read(root/'research.json')['lineage'][-1]['candidate_revision']['reason'],'recover mean')

    def test_dictionary_alternative(self):
        notes={'f.txt':{'X':dict(label='货币资金'),'Y':dict(label='资产总计')}}
        result=quality.definition_checks(notes,'计算总资产',"df['X'] # Y",'X 为资产总计')
        self.assertEqual(result['possible_fields'],[['f.txt','Y','资产总计']])
        self.assertEqual(result['dictionary_vs_evidence'][0][2],'货币资金')
        self.assertFalse(quality.definition_checks(notes,'计算总资产',"df['Y']",'Y 为资产总计'))

    def test_claim_order(self):
        notes={'cash.txt':{'CF':dict(label='现金流出小计'),'NET':dict(label='经营现金流净额')}}
        for text in ('CF（经营现金流净额）','经营现金流净额代码 CF。'):
            result=quality.definition_checks(notes,'比较经营情况',"df['CF']",text)
            self.assertEqual(result['dictionary_vs_evidence'],[['cash.txt','CF','现金流出小计','经营现金流净额']])
            self.assertEqual(result['possible_fields'][0][1],'NET')

    def test_formulas_are_not_field_claims(self):
        notes={'f.txt':{'X':dict(label='资产总计'),'Y':dict(label='负债合计')}}
        for text in ('Y / X（负债合计除以资产总计）','Y × X（负债合计-资产总计）'):
            self.assertFalse(quality.definition_checks(notes,'计算比率',"df['Y']/df['X']",text))

    def test_scope_note_is_advisory(self):
        (self.src/'TASK.md').write_text('按年末样本进行历史填充','utf8')
        program=PROGRAM+"Path('output/evidence.md').write_text('历史来源包含季度记录',encoding='utf8')"
        root=self.run_task([dict(action='run_code',code=program),dict(action='finish')])
        state=core.read(root/'state.json')
        self.assertEqual(state['status'],'checked')
        self.assertIn('frequency_review',state['completion_review']['scope_check'])

    def fake_agent(self, handler):
        with patch.dict(os.environ,{'DEEPSEEK_API_KEY':'fake-key'}):
            agent=model.DeepSeek(transport=httpx.MockTransport(handler))
        self.addCleanup(agent.client.close)
        agent.actions=True
        return agent

    def test_sdk_reviewer_and_usage(self):
        import openai
        replies=iter([dict(action='run_code',code=PROGRAM),dict(action='finish'),
                      dict(verdict='pass',reason='ok',fields=[])])
        requests=[]
        def handle(req):
            self.assertEqual(str(req.url),'https://api.deepseek.com/chat/completions')
            self.assertEqual(req.headers['authorization'],'Bearer fake-key')
            body=json.loads(req.content)
            self.assertEqual(body['model'],'deepseek-v4-flash')
            self.assertEqual(body['reasoning_effort'],'high')
            self.assertEqual(body['thinking'],{'type':'enabled'})
            requests.append(body)
            choice=dict(message=dict(content=json.dumps(next(replies))),finish_reason='stop')
            return httpx.Response(200,json=dict(choices=[choice],model='deepseek-flash',created=123,system_fingerprint='test',usage=dict(total_tokens=11,prompt_tokens=7,completion_tokens=4,
                prompt_cache_hit_tokens=3,completion_tokens_details=dict(reasoning_tokens=2))))
        agent=self.fake_agent(handle)
        self.assertIsInstance(agent.client,openai.OpenAI)
        self.assertEqual(agent.client.max_retries,0)
        agent.independent_review=True
        root=core.start(self.src,self.runs,agent)
        state=core.read(root/'state.json')
        self.assertEqual(state['status'],'checked')
        self.assertEqual(state['independent_review']['verdict'],'pass')
        self.assertEqual(sum(u['total_tokens'] for u in state['usage']),33)
        self.assertEqual(len(requests),3)
        for item in state['usage']:
            self.assertEqual(item['api_model'],'deepseek-flash')
            self.assertEqual(item['api_created'],123)
            self.assertEqual(item['api_system_fingerprint'],'test')
            self.assertEqual(item['prompt_cache_hit_tokens'],3)
            self.assertEqual(item['completion_tokens_details']['reasoning_tokens'],2)

    def test_http_error_handling(self):
        def timeout(req):
            raise httpx.ReadTimeout('offline')
        agent=self.fake_agent(timeout)
        with patch('completion.time.sleep') as sleep, self.assertRaises(model.APITimeoutError):
            completion.request(agent,{},lambda:60,lambda *a,**kw:None)
        self.assertEqual([call.args[0] for call in sleep.call_args_list],[2,5,15,30])
        agent=self.fake_agent(lambda req:httpx.Response(401,text='private'))
        with patch('completion.time.sleep') as sleep,self.assertRaises(model.APIStatusError) as ctx:
            completion.request(agent,{},lambda:60,lambda *a,**kw:None)
        self.assertEqual(ctx.exception.status_code,401)
        self.assertNotIn('private',str(ctx.exception))
        sleep.assert_not_called()
