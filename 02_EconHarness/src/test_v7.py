import json
import tempfile
import unittest
from pathlib import Path
import core
import model
import quality
import units
from project import save


class V7(unittest.TestCase):
    action='{"action":"run_code","code":"print(42)"}'
    prefix='</｜｜DSML｜｜ parameter>\n<｜｜DSML｜｜ parameter name='

    def test_empty_tails(self):
        for tail in (',"research":[]}',self.prefix+'"args":null,"steps":null}',
                     self.prefix+'"steps" string="false">null}',
                     self.prefix+'"tool" string="false">null'+self.prefix+'"datasets" string="false">[]'):
            diagnostic={}
            parsed=model.parse_action(self.action+tail+model.DSML_END,diagnostic)
            self.assertEqual(parsed,json.loads(self.action))
            self.assertEqual(diagnostic['cleanup'],'dsml_empty_params')

    def test_ambiguous_tails(self):
        for fragment in ('"args":{"x":1}}','"reason":null}','"action":"finish"}',
                         '"steps":null,"steps":null}','"datasets":["x"]}',
                         '"stage":"main"}','"major":false}','"research":[{}]}',
                         '"tool" string="true">null','"steps" string="false">null}\n{}'):
            with self.assertRaises(model.ProtocolError):
                model.parse_action(self.action+self.prefix+fragment+model.DSML_END)
        suffix=self.prefix+'"steps":null}'+model.DSML_END
        for raw in (self.action+suffix[:-1],self.action+suffix+self.action,
                    '{"action":"finish"}'+suffix,self.action.replace('42)','42')+suffix,
                    self.action[:-1]+',"steps":null}'+suffix):
            with self.assertRaises(model.ProtocolError):
                model.parse_action(raw)

    def test_scale(self):
        for text,expected in [('以人民币元计，注意单位是千',1000),('单位：万元',10000),
                              ('单位为百万股',1e6),('单位为亿元',1e8),('以%表示',0.01),('单位是基点',0.0001)]:
            self.assertEqual(units.source(text)['to_base'],expected)
        self.assertTrue(units.source('单位千元，单位万元')['uncertain'])
        self.assertIsNone(units.source('股价单位为元'))
        self.assertIsNone(units.source('以手计'))

    def test_hint_scope(self):
        notes={'data':{'Value':dict(label='固定资产原值',definition='单位为万元')}}
        self.assertFalse(units.hints(notes,task='计算营收'))
        self.assertTrue(units.hints(notes,task='计算资产原值'))
        self.assertTrue(units.hints(notes,task='检查 Value'))
        self.assertTrue(units.hints(notes,refs={'Value'}))

    def test_claims(self):
        notes={'data':{'Value':dict(definition='单位为万元')}}
        for claim,wrong in [('换算为元时乘1',True),('换算为元时乘10000',False),
                            ('转换为亿元需除以10000',False),('换算为股时乘1',False),
                            ('；Other换算为元乘1',False)]:
            result=units.review(notes,{'Value'},'Value '+claim)
            self.assertEqual('conflict' in result['data/Value'],wrong)

    def test_paired_labels(self):
        notes={'x':{'Open':dict(label='开盘价格'),'Close':dict(label='收盘价格')}}
        for claim,wrong in [('Open / Close：开盘价格 / 收盘价格',False),
                            ('元数据（如 Close=“开盘价格”）',False),('Close（开盘价格）',True),
                            ('Open / Close：开盘价格 / 收盘价格；Close=开盘价格',True)]:
            report=quality.definition_checks(notes,'',"x=['Open','Close']",claim)
            self.assertEqual(bool(report.get('dictionary_vs_evidence')),wrong)

    def test_revision_trail(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            (p/'data').mkdir()
            (p/'TASK.md').write_text('金额','utf8')
            (p/'data/a.csv').write_text('Amount\n1\n','utf8')
            (p/'data/a.txt').write_text('Amount [金额] - 单位为千元','utf8')
            save(p/'task.json',{'submission':{'schema':{'required':['x']}}})
            code="""from pathlib import Path
field='Amount'
Path('output/answer.json').write_text('{"x":1}')
Path('output/evidence.md').write_text('Amount 换算为元乘1','utf8')
"""
            actions=iter([dict(action='run_code',code=code),
                          dict(action='run_code',code=code.replace(':1}',':1000}').replace('乘1','乘1000')),
                          dict(action='finish',reason='字典单位为千元')])
            contexts=[]
            def agent(ctx,left):
                contexts.append(ctx)
                return next(actions)
            root=core.start(p,p/'runs',agent)
            self.assertEqual(core.read(root/'state.json')['status'],'checked')
            self.assertEqual(contexts[0]['unit_hints']['a.txt/Amount']['to_base'],1000)
            history=core.read(root/'research.json')['lineage']
            self.assertIn('conflict',history[0]['unit_review']['a.txt/Amount'])
            self.assertNotIn('conflict',history[1]['unit_review']['a.txt/Amount'])
            self.assertEqual(history[1]['candidate_revision']['reason_source'],'finish')
            self.assertEqual(history[1]['candidate_revision'],core.read(root/'candidate-2.json')['revision'])
