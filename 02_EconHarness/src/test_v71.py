"""Synthetic V7.1 regressions. No benchmark inputs or network."""
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy

import completion
import core
import quality
import research
import schemes
from project import init,save


class History(unittest.TestCase):
    def test_dictionary_hints(self):
        notes={'a':{'A':dict(label='存货总计'),'B':dict(label='投资活动产生的现金流量净额')}}
        self.assertEqual({x[1] for x in quality.matches(notes,'求总存货和投资活动现金流量净额')},{'A','B'})

    def test_zero_counts(self):
        for text in ['重复的有效行数：0','未匹配样本数为0','缺失行数=0',
                     '排除的观测数：0','异常样本数为0，最终样本量为33','有效行数：0.1']:
            self.assertFalse(quality.zero_sample(text),text)
        for text in ['有效样本量为0','重复行数为0，筛选后有效行数=0',
                     '- 合并后行数：0','甲组 样本量：0','去重后有效观测数为0']:
            self.assertTrue(quality.zero_sample(text),text)

    def test_history_policy(self):
        task='年度公司数据，按同公司历史观测填充，不限间隔。'
        positive='历史来源为同一公司的所有报告日，含季度报表。'
        self.assertIsNotNone(completion.frequency_claim(task,positive))
        for evidence in ['主口径仅含年报。若改用季报历史值将改变样本。',
                         '历史来源为年报，不使用季度数据。','## 对照\n'+positive]:
            self.assertIsNone(completion.frequency_claim(task,evidence))
        self.assertIsNone(completion.frequency_claim(task+'历史来源允许使用季度报表。',positive))
        self.assertIsNone(completion.source_policy('逐月前向填充'))
        self.assertIsNone(completion.source_policy('年度平均收益'))
        self.assertIsNone(completion.source_policy('年度均值插补'))
        self.assertNotIn('回溯',completion.source_policy('年度样本用未来观测后向填充'))

    def test_inspect(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/'trial-2/output'
            folder.mkdir(parents=True)
            (folder/'evidence.md').write_text('首行\n供体数据\n供体2','utf8')
            state=dict(last_trial=2,lineage=[dict(round=2)])
            inspect=lambda **opts:completion.inspect_result(root,state,**opts)
            result=inspect(part='evidence',query='供体',start=3)
            self.assertEqual(result['hits'],1)
            self.assertEqual(result['evidence'],'3: 供体2')
            self.assertEqual(inspect(part='evidence',round=2)['lines'],3)
            for opts in [dict(part='../TASK.md'),dict(part='evidence',base=1),
                         dict(query=''),dict(part='answer'),dict(part='evidence',start=-1)]:
                with self.assertRaises(ValueError):
                    inspect(**opts)

    def test_review_only_conflicts(self):
        issue=dict(key='variable/Old',candidate='New',file='sheet',actual='原字段',
                   declared='新字段',confirmed_in_evidence=True)
        base=dict(rounds=4,lineage=[dict(round=3,registry_conflicts=[issue])],
                  revisions=[dict(key='variable/Old',revision=1)],research={'variable/Old':dict(revision=1)})
        for mode,why,contract in [('M1','由Old更正为New',{}),('M0','',{}),
                                  ('M0','不应由Old更正为New',{}),
                                  ('M0','由Old更正为New',dict(required=['variable/Old']))]:
            state=deepcopy(base)
            research.reconcile(state,dict(mode=mode,contract=contract),why)
            self.assertIn('needs_review',state['research']['variable/Old'])
            self.assertNotIn('variable/New',state['research'])
        inherited=deepcopy(base)
        inherited['revisions']=[]
        research.reconcile(inherited,dict(mode='M0'),'由Old更正为New')
        self.assertEqual(inherited['research'],base['research'])

    def test_registry_commit_and_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            p=base/'src'
            (p/'data').mkdir(parents=True)
            (p/'data/table.csv').write_text('Bad,Good\n1,2\n','utf8')
            (p/'data/table.txt').write_text('Bad [销售成本] - 元\nGood [销售收入] - 元','utf8')
            (p/'TASK.md').write_text('年度销售收入，使用历史观测填充。','utf8')
            save(p/'task.json',{'submission':{'schema':{'required':['x']}}})
            project=base/'workspace'
            init(project)
            code="""from pathlib import Path
field='Good'
Path('output/answer.json').write_text('{"x":2}')
Path('output/evidence.md').write_text('销售收入字段：Good（销售收入）。历史来源为所有报告日。','utf8')
"""
            actions=iter([dict(action='run_code',code=code,research=[dict(kind='variable',name='Bad',
                                definition='销售收入；单位元',reason='初次声明')]),
                          dict(action='call_tool',tool='inspect_result',args=dict(part='evidence',query='销售收入')),
                          dict(action='finish',reason='由Bad更正为Good。历史范围需要复核。')])
            seen=[]
            def agent(ctx,left):
                seen.append(ctx)
                return next(actions)
            run=core.start(p,base/'runs',agent,project=project,scheme='main')
            saved=core.read(run/'research.json')
            self.assertEqual(core.read(run/'state.json')['status'],'checked')
            self.assertIn('source_policy',seen[0])
            self.assertIn('source_decision',seen[1]['completion_review'])
            self.assertIn('销售收入',seen[2]['recent'][0][1]['evidence'])
            self.assertEqual(saved['registry_audit'][0]['resolution'],'rekeyed')
            self.assertEqual(saved['revisions'][0]['key'],'variable/Bad')
            self.assertEqual(set(saved['current']),{'variable/Good'})
            self.assertEqual(set(schemes.load(project,'main')[1]),{'variable/Good'})
            self.assertEqual(saved['lineage'][-1]['final_definitions'],{'variable/Good':1})
            self.assertTrue(saved['lineage'][-1]['source_review']['finish_reason'])
