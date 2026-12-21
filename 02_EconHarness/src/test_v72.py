"""Offline regression tests using only synthetic tasks."""
import tempfile
import unittest
from pathlib import Path

import completion
import core
import schemes
import table_review
from project import init,save
from test_research import trial,change


class Closing(unittest.TestCase):
    def test_source_clauses(self):
        task='年度公司数据，按同公司历史观测填充，不限间隔。'
        for text in ['历史只用年末，不引入季度或中期观测。','历史来源未引入季报。']:
            self.assertIsNone(completion.frequency_claim(task,text))
        for text in ['不引入未来信息，但历史来源使用季度报表。','历史来源用季度报表，不使用未来信息。']:
            self.assertTrue(completion.frequency_claim(task,text))

    def test_precision(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            raw=out/'raw.csv'
            raw.write_text('amount\n10000000000.01\n10000000000.03\n')
            report=out/'summary.csv'
            task='样本标准差，分位数线性插值'
            report.write_text('variable,count,mean,sd,median\namount,2,10000000000,0.01414,10000000000\n')
            result=table_review.check(out,task,"df.to_csv(file,float_format='%.10g')")
            self.assertEqual(result[report.name]['differences'],2)
            self.assertIn('format',result)
            report.write_text('variable,count,mean,sd,median\namount,2,10000000000.02,0.01414,10000000000.02\n')
            self.assertFalse(table_review.check(out,task,''))
            (out/'another.csv').write_bytes(raw.read_bytes())
            report.write_text('variable,count,mean,sd\namount,1,0,0\n')
            self.assertFalse(table_review.check(out,task,''))

    def test_project_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            src=base/'task'
            project=base/'project'
            init(project)
            (src/'data').mkdir(parents=True)
            (src/'data/sample.csv').write_text('x\n2\n4\n6\n')
            (src/'TASK.md').write_text('mean')
            save(src/'task.json',{'submission':{}})
            actions=[trial('x\n2\n4\n6'),dict(action='finish')]
            run=core.start(src,base,core.scripted(actions),project=project,scheme='main')
            inputs=core.read(run/'inputs.json')
            self.assertEqual(schemes.load(project,'main')[1],{})
            self.assertFalse(schemes.previous_fields(project,'other',inputs))
            self.assertFalse(schemes.previous_fields(project,'main',{'sample.csv':'changed'}))
            hints=schemes.previous_fields(project,'main',inputs)
            self.assertFalse(hints['confirmed'])
            self.assertEqual(hints['columns']['table.csv'],['x'])
            captured=[]
            def next_stage(ctx,remaining):
                captured.append(ctx)
                return dict(action='report_blocker',reason='done')
            core.start(src,base,next_stage,project=project,scheme='main')
            self.assertEqual(captured[0]['previous_observed_fields'],hints)
            self.assertEqual(captured[0]['research'],{})
            # A changed default marks implicit dependencies for review.
            actions[0]=dict(actions[0],research=change('log(x)'))
            core.start(src,base,core.scripted(actions),project=project,scheme='@project')
            self.assertFalse(schemes.previous_fields(project,'main',inputs))
