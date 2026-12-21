import unittest, tempfile, json, shutil
from pathlib import Path
import quality, bench_worker, model


class Pilot(unittest.TestCase):
    def test_prompts(self):
        base=model.system_prompt()
        self.assertIn('关键假设',base)
        self.assertNotIn('debt/assets',base)
        self.assertNotIn('上轮格式错误',base)
        self.assertIn('上轮格式错误',model.system_prompt(retry=1))
        self.assertIn('沿用已核实结果',model.system_prompt(retry=2))

    def test_mock_request(self):
        from unittest.mock import Mock
        agent=model.DeepSeek.__new__(model.DeepSeek)
        agent.client=Mock()
        agent.actions=True
        agent.usage=[]
        agent.model='offline'
        agent.chat=Mock(return_value=('{"action":"finish"}','stop',None))
        self.assertEqual(agent({'protocol_retry':1},50)['action'],'finish')
        self.assertEqual(agent.last_response['retry'],1)
        self.assertEqual(agent.chat.call_args.args[0],model.system_prompt(retry=1))

    def test_duplicate(self):
        reply='{"action":"run_code","code":"print(1)"}'
        diag={}
        self.assertEqual(model.parse_action(reply*3,diag)['code'],'print(1)')
        self.assertEqual(diag['cleanup'],'duplicate_action')
        with self.assertRaises(ValueError):
            model.parse_action(reply+reply.replace('1','2'))

    def test_quality(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            (out/'answer.json').write_text('{"available":false}')
            (out/'evidence.md').write_text('- 结论（available）：true。行数：0','utf8')
            warn,block=quality.inspect(out)
            self.assertTrue(warn and block)
            (out/'evidence.md').write_text('available: false。额外重复行数：0。重复键行数：0。','utf8')
            self.assertEqual(quality.inspect(out),([],[]))

    def test_cache(self):
        import pandas as pd
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            for n in range(3):
                root=base/f'trial-{n}'
                (root/'data').mkdir(parents=True)
                file=root/'data/a.xlsx'
                if n==1:
                    shutil.copyfile(base/'trial-0/data/a.xlsx',file)
                else:
                    pd.DataFrame({'x':['000005',None],'y':[1+n,2]}).to_excel(file,index=False)
                bench_worker.execute(root,f"""import pandas as pd
a=pd.read_excel('data/a.xlsx',dtype=str,header={0 if n!=1 else None})
assert a.iloc[{-2},0]=='000005' and a.iloc[-2,1]=='{1+n if n!=1 else 1}'
""",40)
            runs=[json.loads(x) for x in (base/'execution.jsonl').read_text().splitlines()]
            self.assertEqual([x['reads'][0]['hit'] for x in runs],[False,True,False])
