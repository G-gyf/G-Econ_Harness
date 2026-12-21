"""Offline integration tests. Never launch DSH or change a recorded batch."""
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import alignment as a
import headless as h
import launcher


class Alignment(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        report=root/'reports'/'DEV03_alignment'
        report.mkdir(parents=True)
        shutil.copyfile(a.REPORT/'plan.json',report/'plan.json')
        shutil.copyfile(a.p/'hashes.json',root/'hashes.json')
        # Keep SOURCES pointing to the read-only originals. All writes stay under tmp.
        for obj,field,value in [(a,'REPORT',report),(a,'root',root),(h,'root',root),
                                (h,'p',root),(a,'DSH',root/'reports/compact/DeepSeek')]:
            mock=patch.object(obj,field,value)
            mock.start()
            self.addCleanup(mock.stop)
        self.home=a.DSH/a.BATCH
        self.summary=report/'summary.md'
        self.called=[]
        for name,fn in [('execute',self.fake_run),('trace',self.fake_trace),
                        ('preflight',lambda tool:['fake'])]:
            mock=patch.object(h,name,fn)
            mock.start()
            self.addCleanup(mock.stop)

    def fake_run(self,args,folder,home,k,timeout):
        self.called.append(k)
        self.assertTrue(folder.is_relative_to(a.root))
        if k=='Q58':
            raise h.subprocess.TimeoutExpired(['fake'],timeout)
        # Make a prior success regress and a prior error pass.
        from run import gold
        answer=dict(gold[k])
        if k=='Q57':
            answer['count']=0
        out=folder/'output'
        (out/'answer.json').write_text(json.dumps(answer),'utf8')
        (out/'evidence.md').write_text('offline','utf8')
        (out/'analysis.py').write_text('# offline','utf8')
        return 0

    @staticmethod
    def fake_trace(folder,home,r):
        r.update(model='deepseek-v4-flash',effort='high',totalTokens=5)

    def test_partial_and_resume(self):
        h.run('DeepSeek',a.BATCH,a.IDS,'prepare')
        self.assertIn('待补齐',self.summary.read_text('utf8'))
        with patch('builtins.input',side_effect=['3','取消']):
            launcher.launch()
        self.assertEqual(self.called,[])
        h.run('DeepSeek',a.BATCH,a.IDS[:2],'run',['fake'])
        self.assertIn('待补齐',self.summary.read_text('utf8'))
        with patch('builtins.input',side_effect=['3','RUN']):
            launcher.launch()
        self.assertEqual(self.called,list(a.IDS))
        plan,orig,v4,v5,aligned=a.collect()
        self.assertEqual(orig['Q57']['status'],'auto_ok')
        self.assertEqual(aligned['Q57']['status'],'issues')
        self.assertEqual(aligned['Q58']['status'],'stopped')
        self.assertEqual(aligned['Q59']['status'],'auto_ok')
        self.assertEqual(aligned['Q49']['status'],'stopped')
        self.assertEqual(a.totals(aligned,a.ALL)[:2],[97,2])
        self.assertEqual([a.totals(t,a.COMMON)[0] for t in [orig,v4,v5]],[93,86,92])
        self.assertIn('97/100',self.summary.read_text('utf8'))
        with (a.REPORT/'comparison.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),100)
        self.assertIn('V7.1结果',rows[0])
        self.assertEqual(rows[-1]['V7.1结果'],'有误')
        self.assertEqual([x['题号'] for x in rows if x['DSH选用批次']==a.BATCH],list(a.IDS))
        with patch('builtins.input',side_effect=['3','4']):
            launcher.launch()
            launcher.launch()
        self.assertEqual(self.called,list(a.IDS))

    def test_reject_drift(self):
        for ids,timeout in [(['Q49'],1200),(a.IDS,1300)]:
            with self.assertRaises(ValueError):
                h.run('DeepSeek',a.BATCH,ids,'run',['fake'],timeout)
        self.assertEqual(self.called,[])
        h.run('DeepSeek',a.BATCH,['Q57'],'run',['fake'])
        record=self.home/'Q57.json'
        row=a.get(record)
        for changes in [dict(effort='low'),dict(model='other'),dict(id='Q01'),dict(status='auto_ok')]:
            record.write_text(json.dumps(dict(row,**changes)),'utf8')
            with self.assertRaises(ValueError):
                a.collect()
        record.write_text(json.dumps(row),'utf8')
        meta=self.home/'batch.json'
        meta.write_text(json.dumps(dict(a.get(meta),version='wrong')),'utf8')
        with self.assertRaises(ValueError):
            a.collect()


if __name__=='__main__':
    unittest.main()
