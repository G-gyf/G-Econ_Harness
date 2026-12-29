import tempfile,unittest,uuid
from pathlib import Path
from types import SimpleNamespace
import conversation as c
import data_tools
from unittest.mock import Mock,patch

class TestConversation(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.jobs=self.root/'jobs'
        self.scope=uuid.uuid4().hex

    def add(self,parent=None,kind='discussion',text='原文'):
        job=self.jobs/uuid.uuid4().hex
        cfg=c.link(self.jobs,parent,job,self.scope)
        c.write(job/'job.json',dict(cfg,kind=kind,text=text))
        if kind=='discussion':c.write(job/'discussion.json',dict(reply='答复'))
        return job.name

    def test_long(self):
        head=self.add(text='最早')
        for i in range(30):head=self.add(head,text=f'决定{i}')
        session=c.Session(self.jobs,head)
        self.assertEqual(len(session.context()['recent']),6)
        self.assertIn('决定3',session.history(5)['text'])
        self.assertNotIn('决定3',str(session.context()['recent']))
        for bad in [0,False,-1,32]:
            with self.assertRaises(ValueError):session.history(bad)
        self.assertFalse(session.versions)

    def test_nonaccepted(self):
        head=self.add()
        for status in ['paused','failed','running','blocked']:
            head=self.add(head,'research')
            root=self.jobs/head/'runs/r'
            c.write(root/'config.json',{})
            c.write(root/'state.json',dict(status=status,candidate=dict(round=2,artifacts={'answer.json':'test'})))
            c.complete(self.jobs/head)
        self.assertFalse(c.Session(self.jobs,head).versions)

    def test_scope(self):
        first=self.add()
        second=self.add(first)
        path=self.jobs/second/'job.json'
        cfg=c.read(path)
        for change in [dict(thread=second),dict(scope=second),dict(parent=second),dict(parent='../x')]:
            c.write(path,dict(cfg,**change))
            with self.assertRaises(ValueError):c.Session(self.jobs,second)

    def test_layout_and_benchmark(self):
        p=self.root/'data/a.csv'
        p.parent.mkdir()
        p.write_text('id,x\n1,10\n2,20\n3,30\n','utf8')
        f=self.root/'conversation.json'
        c.write(f,dict(layouts=[dict(file=p.name,sha=c.digest(p),sheet=0,start=3)]))
        cfg=dict(conversation_sha256=c.digest(f))
        c.write(self.root/'config.json',cfg)
        self.assertEqual(data_tools.headers(self.root,p.name)['start'],3)
        self.assertEqual(len(data_tools.frame(self.root,p.name)[0]),2)
        agent=SimpleNamespace(session=c.Session(self.jobs,self.add()))
        allowed={}
        c.bind(self.root,agent,cfg,allowed)
        self.assertIn('read_turn',allowed)
        cfg['benchmark']=True
        c.write(self.root/'config.json',cfg)
        self.assertEqual(data_tools.headers(self.root,p.name)['start'],2)
        self.assertEqual(len(data_tools.frame(self.root,p.name)[0]),3)
        allowed={}
        self.assertFalse(c.bind(self.root,agent,cfg,allowed))
        self.assertFalse(allowed)
        c.write(f,{})
        with self.assertRaises(ValueError):c.bind(self.root,agent,dict(cfg,benchmark=False),{})

    def test_spans(self):
        self.assertEqual(c.record_study({},dict(decisions=['保留原值','虚构']), '全部保留原值','x'),
                         dict(decisions=[dict(text='保留原值',source='x')]))

    def test_snapshot_retry(self):
        temp=Mock()
        locked=PermissionError()
        locked.winerror=5
        temp.replace.side_effect=[locked,locked,'saved']
        with patch('project.time.sleep'):
            self.assertEqual(c.replace_snapshot(temp,'state.json'),'saved')
            temp.replace.side_effect=locked
            with self.assertRaises(PermissionError):c.replace_snapshot(temp,'state.json')
            self.assertEqual(temp.replace.call_count,9)
