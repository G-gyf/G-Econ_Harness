"""No network or real batch writes."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import econ
import econ_resume as resume
from run import get,digest
from batch import save


class Resume(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.home=self.root/'reports'
        self.path=self.root/'exports/Q01'
        (self.path/'output').mkdir(parents=True)
        self.home.mkdir()

    def test_writer(self):
        with resume.writer(self.home):
            with self.assertRaises(RuntimeError),resume.writer(self.home):
                self.fail()
        with resume.writer(self.home):
            pass

    def test_eligibility(self):
        for execution,failure in [('completed','answer'),('failed','protocol'),('timeout','timeout'),
                                  ('completed','network'),('failed','api'),('failed','code')]:
            self.assertIsNone(resume.retry_reason(dict(execution=execution,failure_type=failure)))
        for execution in ('interrupted','running'):
            self.assertTrue(resume.retry_reason(dict(execution=execution)))

    def test_frozen(self):
        plan=self.root/'reports/DEV03_alignment/plan.json'
        plan.parent.mkdir()
        save(plan,{'sources':{'fixed':{}}})
        record=self.root/'reports/compact/EconHarness/fixed/Q01.json'
        record.parent.mkdir(parents=True)
        save(record,dict(id='Q01',status='auto_ok'))
        with patch.multiple(econ,p=self.root,root=self.root,
                            evaluate=lambda path,row:row.update(status='issues')), \
             patch.object(econ,'reports'),patch.object(econ,'folder'):
            econ.main('grade',['Q01'],'fixed')
        self.assertEqual(get(record)['status'],'auto_ok')

    def test_restart(self):
        launches=[]
        ids=['Q01','Q02']
        def pack(q,path):
            (path/'output').mkdir(parents=True)
        def launch(path,home,row):
            launches.append(row['id'])
            (path/'output/evidence.md').write_text(str(len(launches)))
            row.update(execution='completed',seconds=2)
            if len(launches)==1:
                row.update(execution='failed',failure_type='network')
                save(home/'Q01.trace.json',{'note':'first'})
        def evaluate(path,row):
            row.update(status='auto_ok' if row['execution']=='completed' else 'stopped')
        with patch.dict(os.environ,DEEPSEEK_API_KEY='fake'), \
             patch.multiple(econ,root=self.root,p=self.home,preflight=lambda:None,
                            check=lambda k:None,launch=launch,evaluate=evaluate,summarize=lambda h:None), \
             patch.multiple(econ.compact,pack_one=pack,version=lambda:'stub'), \
             patch.object(econ,'digest',lambda f:'constant'),patch.object(econ,'reports'),patch.object(econ,'folder'):
            econ.main('run',ids,'trial')
            self.assertEqual(launches,['Q01'])
            first=digest(econ.reports/'Q01.json')
            with patch.object(econ,'digest',lambda f:'modified'),self.assertRaises(ValueError):
                econ.main('run',ids,'trial')
            econ.main('run',ids,'trial')
            econ.main('run',ids,'trial')
            self.assertEqual(launches,['Q01','Q01','Q02'])
            archived=econ.reports/'attempts/Q01/001'
            self.assertEqual(digest(archived/'Q01.json'),first)
            self.assertEqual((archived/'output/evidence.md').read_text(),'1')
            self.assertEqual(get(archived/'Q01.trace.json')['note'],'first')
            self.assertEqual(get(econ.reports/'Q01.json')['archived_attempts'],1)
            self.assertEqual((econ.folder/'Q01/output/evidence.md').read_text(),'2')
