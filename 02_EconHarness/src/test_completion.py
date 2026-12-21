import json, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock,patch
import completion,core,model
from project import save

class Completion(unittest.TestCase):
    def test_retry(self):
        error=model.APIConnectionError
        log=Mock()
        with patch('completion.time.sleep') as sleep:
            a=Mock(side_effect=[error(),error(),42])
            self.assertEqual(completion.request(a,{},lambda:8,log),42)
            self.assertEqual([c.args[0] for c in sleep.call_args_list],[1,2])
            for exc,seconds,attempts in [(error(),1,1),(error(),90,3),(ValueError(),90,1)]:
                a=Mock(side_effect=exc)
                with self.assertRaises(type(exc)):
                    completion.request(a,{},lambda:seconds,log)
                self.assertEqual(a.call_count,attempts)

    def test_review_and_patch(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)
            (p/'data').mkdir()
            (p/'TASK.md').write_text('净利润','utf8')
            (p/'data/x.xlsx').touch()
            (p/'data/x.txt').write_text('P01 [净利润] - 元\\nE01 [营业外支出] - 元','utf8')
            save(p/'task.json',{'submission':{'schema':{'required':['x']},'outputs':{'tables':['output/stats.csv']}}})
            code='''from pathlib import Path
Path('output/answer.json').write_text('{"x":1}')
Path('output/evidence.md').write_text('P01')
'''
            actions=iter([dict(action='run_code',code=code),
                dict(action='run_code',code=code+"Path('output/stats.csv').write_text('x')"),
                dict(action='call_tool',tool='inspect_result',args={'base':2}),
                dict(action='patch_code',base=2,old='P01',new='E01',reason='test'),
                dict(action='patch_code',base=4,old='E01',new='P01',reason='restore'),
                dict(action='run_code',code='raise ValueError()'),
                dict(action='restore_code',base=2,reason='fallback'),
                dict(action='finish')])
            reviews=[]
            def agent(ctx,left):
                reviews.append(ctx['completion_review'])
                return next(actions)
            root=core.start(p,p/'runs',agent)
            s=core.read(root/'state.json')
            self.assertEqual(s['status'],'checked')
            self.assertFalse(reviews[1]['ready'])
            self.assertEqual(s['candidate_rounds'],[2,4,5,7])
            self.assertEqual(reviews[4]['removed'],['x.txt/P01'])
            self.assertEqual(reviews[4]['task_labels_not_referenced']['x.txt/P01'],'净利润')
            self.assertIn('P01',(root/'output/analysis.py').read_text())
            self.assertIn('E01',(root/'trial-4/output/analysis.py').read_text())
            with self.assertRaises(ValueError):
                completion.expand(root,s,dict(action='patch_code',old='Path',new='X'))
            self.assertEqual(model.parse_action('{"action":"patch_code"}')['action'],'patch_code')
