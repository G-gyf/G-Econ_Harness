import unittest,tempfile
from pathlib import Path
from model import parse_action
from core import start,read
from project import save
from h1 import DEMO

class Protocol(unittest.TestCase):
    def test_dsml_end_only(self):
        suffix='</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>'
        action='{"action":"run_code","code":"print(1)"}'
        info={}
        self.assertEqual(parse_action(action+suffix,info)['code'],'print(1)')
        self.assertEqual(info['cleanup'],'dsml_end')
        for extra in (suffix+action, suffix.replace('</｜｜DSML｜｜ invoke>', 'stage=main'), suffix[:20]):
            with self.assertRaises(ValueError):
                parse_action(action+extra)

    def test_json(self):
        self.assertEqual(parse_action('```json\n{"action":"finish"}\n```')['action'],'finish')
        for bad in ('','{}','{"action":"finish"} {"action":"run_code"}','[]'):
            with self.assertRaises(ValueError):
                parse_action(bad)

    def test_usage(self):
        class Agent:
            usage=[]
            def __call__(self,context,left):
                self.usage.append({'total_tokens':10})
                if len(self.usage)==1:
                    return parse_action('bad')
                if len(self.usage)==2:
                    return dict(action='run_code',code=DEMO)
                return dict(action='finish')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'data').mkdir()
            (p/'data/sample.csv').write_text('x\n2\n4\n')
            (p/'TASK.md').write_text('mean')
            save(p/'task.json',{'submission':{}})
            result=start(p,p/'results',Agent())
            state=read(result/'state.json')
            self.assertEqual(state['status'],'checked')
            self.assertEqual(sum(x['total_tokens'] for x in state['usage']),30)

    def test_safe_cleanup(self):
        for tail in ('。',';','```'):
            info={}
            self.assertEqual(parse_action('{"action":"finish"}'+tail,info)['action'],'finish')
            self.assertIn('cleanup',info)
        with self.assertRaises(ValueError):
            parse_action('{"action":"run_code","action":"finish"}')

    def test_multiple_actions_stop(self):
        import json
        class Agent:
            retries=[]
            def __call__(self,context,left):
                self.retries.append(context['protocol_retry'])
                text='{"action":"finish"} {"action":"run_code"}'
                self.last_response={'content':text}
                return parse_action(text)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'data').mkdir()
            (p/'data/sample.csv').write_text('x\n2\n4\n')
            (p/'TASK.md').write_text('mean')
            save(p/'task.json',{'submission':{}})
            agent=Agent()
            result=start(p,p/'results',agent)
            self.assertEqual(agent.retries,[0,1,2])
            self.assertEqual(read(result/'state.json')['failure_type'],'protocol')
            rows=[json.loads(line) for line in (result/'responses.jsonl').read_text('utf8').splitlines()]
            self.assertEqual([row['position'] for row in rows],[20]*3)
            self.assertFalse((result/'output/answer.json').exists())
