import tempfile
import unittest
from pathlib import Path
import completion
import data_tools
import quality


class AuditPaths(unittest.TestCase):
    def test_sources(self):
        code="""left_scope = (
    rows.year.between(2000, 2010) & rows.annual
)
targets = rows.loc[left_scope]
donor_scope = rows.amount.notna()
donors = rows.loc[donor_scope]
out = pd.merge_asof(
    targets, donors, by='firm', on='date'
)
"""
        report=completion.scope_review('匹配历史观测',code)
        self.assertTrue({1,4,5,6,7} <= dict(report['lines']).keys())

    def test_display(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            out=p/'trial-3/output'
            out.mkdir(parents=True)
            (out/'analysis.py').write_text('x=1','utf8')
            state=dict(last_trial=3,lineage=[dict(round=3)])
            for args in (dict(round=3,start_line=1),dict(base=0,start_line=0)):
                self.assertEqual(completion.inspect_result(p,state,**args)['code'],'x=1')
            with self.assertRaises(ValueError):
                completion.inspect_result(p,state,base=3,round=4)

    def test_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/'data').mkdir()
            (p/'data/x.csv').write_text('a,b\n1,2','utf8')
            (p/'data/x.txt').write_text('a [利润] - 元','utf8')
            self.assertEqual(data_tools.headers(p,'data/x.csv')['columns'],['a','b'])
            self.assertEqual(data_tools.headers(p,'x.txt')['fields'],['a'])
            with self.assertRaises(ValueError):
                data_tools.source(p,'data/../../x')
            notes={n:{'a':dict(label='利润')} for n in ('f','g')}
            self.assertEqual(len(quality.matches(notes,'计算利润')),2)
