"""Regression tests for candidate-scoped, offline Desktop publication."""
import tempfile
import unittest
from pathlib import Path

import publication
import report_view
from project import save,catalog


class Publication(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.out=self.root/'output'
        self.out.mkdir()
        save(self.root/'config.json',dict(version='dev',benchmark=False))
        (self.root/'TASK.md').write_text('统计销售额','utf8')
        (self.out/'evidence.md').write_text('## 核心结论\n平均值为 42。\n## 局限与未验证项\n仅含示例。','utf8')
        (self.out/'analysis.py').write_text('# test','utf8')
        save(self.out/'answer.json',dict(mean=42))
        (self.out/'summary.csv').write_text('mean\n42\n','utf8')
        self.record()

    def record(self):
        save(self.root/'state.json',dict(status='checked',rounds=8,candidate=dict(round=7,artifacts=catalog(self.out)),
             independent_review=dict(verdict='pass',candidate=3,reason='old'),
             lineage=[dict(round=3,automatic_checks=[dict(check='wrong')]),dict(round=7,automatic_checks=[])]))

    def test_export(self):
        before=catalog(self.out)
        dest=publication.publish(self.root)
        self.assertEqual(before,catalog(self.out))
        self.assertEqual(set(catalog(dest)),{'report.html','evidence.html','report.md','report.json','evidence.json','evidence.md'})
        self.assertIn('程序核验记录',(dest/'evidence.md').read_text('utf8'))
        r=publication.load(dest/'report.json')
        e=publication.load(dest/'evidence.json')
        self.assertEqual(r['kind'],'结果简报')
        self.assertEqual(e['checks'],[])
        self.assertFalse(e['review_matches'])
        self.assertFalse(e['replayed'])
        self.assertEqual(e['compared'],1)
        self.assertEqual(e['narrative_numbers'],{'42':['mean']})
        page=(dest/'report.html').read_text('utf8')
        self.assertIn('复核未覆盖本版',page)
        self.assertNotIn('独立复核通过',page)
        self.assertIn('查看汇总表',page)

    def test_tamper(self):
        (self.out/'summary.csv').write_text('mean\n8\n','utf8')
        with self.assertRaisesRegex(ValueError,'summary.csv'):
            publication.publish(self.root)
        self.assertFalse((self.root/'publication').exists())

    def test_conflict(self):
        save(self.out/'answer.json',dict(mean=24,conclusion='均值为 555。'))
        self.record()
        r,e=publication.build(self.root)
        self.assertEqual(e['conflicts'][0]['expected'],24)
        self.assertEqual(e['narrative_numbers']['555'],[])
        self.assertIn('数值存在差异',report_view.page(r,e))
        self.assertIn('尚未在结果字段中定位',report_view.page(r,e))

    def test_inert_content(self):
        save(self.out/'answer.json',dict(title='<script>bad()</script>',conclusion='![x](https://example.com)\n<img src=x>'))
        self.record()
        page=report_view.page(*publication.build(self.root))
        self.assertNotIn('<script',page)
        self.assertNotIn('<img',page)
        self.assertIn('&lt;script&gt;',page)

    def test_blocked_or_exam(self):
        save(self.root/'config.json',dict(benchmark=True))
        with self.assertRaises(ValueError):publication.publish(self.root)
        save(self.root/'config.json',dict(benchmark=False))
        save(self.root/'state.json',dict(status='blocked'))
        with self.assertRaises(ValueError):publication.publish(self.root)
