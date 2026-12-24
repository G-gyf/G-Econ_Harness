"""Offline WorkBuddy regression checks. No CLI calls."""
import json,tempfile,shutil,unittest
from unittest.mock import patch
from pathlib import Path
import headless as h, workbuddy as w

class Checks(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)

    def test_audit(self):
        f=self.root/'events'
        for model,name,cmd,flag in [('wrong','Read','','model_mismatch'),(w.MODEL,'WebSearch','','tool:WebSearch'),(w.MODEL,'Bash','curl example','network_command')]:
            ev=[dict(type='system',subtype='init',model=model),dict(type='assistant',message=dict(content=[dict(type='tool_use',name=name,input=dict(command=cmd))]))]
            f.write_text('\n'.join(map(json.dumps,ev)))
            self.assertIn(flag,w.parse_log(f)[3]['flags'])

    def test_tokens(self):
        d=dict(inputTokens=26209,cacheReadInputTokens=107776,cacheCreationInputTokens=0,outputTokens=2917)
        result=dict(modelUsage={w.MODEL:d},usage=dict(input_tokens=133985,output_tokens=2917))
        self.assertEqual(w.save_usage(self.root,'Q01',result,10,w.MODEL)['totalTokens'],136902)

    def test_resume(self):
        shutil.copyfile(h.p/'hashes.json',self.root/'hashes.json')
        calls=[]
        def fake(args,folder,home,k,*rest):
            calls.append(k)
            (home/(k+'.wb.jsonl')).write_text('test')
            if len(calls)==1:raise RuntimeError('WB_NETWORK')
            (folder/'output/answer.json').write_text('{}')
            return 0
        with patch.object(h,'root',self.root),patch.object(h,'p',self.root),patch.object(w,'execute',fake):
            def run(version='test'):
                h.run('WorkBuddy','demo',['Q01'],'run',('mock',version))
            run()
            with self.assertRaises(ValueError):run('changed')
            run()
            run()
            self.assertEqual(len(calls),2)
            home=self.root/'reports/compact/WorkBuddy/demo'
            self.assertEqual(h.get(home/'wb_totals.json')['archived'],1)
            self.assertEqual(h.get(home/'Q01.json')['retries'],1)
if __name__=='__main__':unittest.main()
