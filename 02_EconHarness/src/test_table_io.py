"""Offline regression checks for table layout, native tools and portable recipes."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import core, bench_worker, pipeline, data_tools as dt


class SharedTables(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.src=self.base/'task'
        self.data=self.src/'data'
        self.data.mkdir(parents=True)
        self.file=self.data/'panel.csv'
        self.file.write_text('Stkcd,F101001A\n股票代码,账面市值比A\n没有单位,倍\n000002,2\n000003,4\n','utf-8-sig')

    def test_m0_portable_replay(self):
        (self.src/'TASK.md').write_text('对账面市值比做描述统计','utf8')
        core.save(self.src/'task.json',dict(submission={}))
        code="""import json
from pathlib import Path
d=tables['summary'].iloc[0]
assert tables['data'].iloc[0,0]=='000002'
Path('output/answer.json').write_text(json.dumps(dict(n=int(d.n),mean=float(d['mean']))))
Path('output/evidence.md').write_text('panel.csv F101001A ddof=1')
"""
        agent=core.scripted([
            dict(action='execute_plan',steps=[
                dict(tool='load_dataset',args=dict(file='data/panel.csv',name='data')),
                dict(tool='describe_table',args=dict(source='data',name='summary',columns=['F101001A'],by=[],ddof=1))]),
            dict(action='run_code',datasets=['data','summary'],code=code),
            dict(action='finish')])
        with patch.object(core,'execute',bench_worker.execute):
            run=core.start(self.src,self.base/'runs',agent,replay=True,research_checks=True)
        state=core.read(run/'state.json')
        self.assertEqual(state['status'],'checked',state['recent'])
        self.assertEqual(pipeline.registry(run)['data']['parameters']['start'],4)
        for folder in (run,run/f"replay-{state['rounds']}"):
            self.assertEqual(core.read(folder/'output/answer.json'),dict(n=2,mean=3))

    def test_layout_cache_and_columns(self):
        name=self.file.name
        self.assertEqual(dt.headers(self.src,name)['start'],4)
        self.assertEqual(dt.profile(self.src,name)['rows'],2)
        stats=core.TOOLS['describe'](self.src,name,['Stkcd','F101001A'],1)['fields']
        self.assertIn('error',stats['Stkcd'])
        self.assertEqual(stats['F101001A']['p25'],2.5)
        self.assertEqual(stats['F101001A']['p75'],3.5)
        self.assertTrue(dt.profile(self.src,name)['cache_hit'])
        self.file.write_text('Stkcd,F101001A\n股票代码,账面市值比A\n000001,6\n','utf8')
        self.assertEqual(dt.profile(self.src,name)['start'],3)
        self.assertIsNone(core.TOOLS['describe'](self.src,name,'F101001A',1)['sd'])
        self.file.write_text('Stkcd,F101001A\n000001,6\n000002,9\n','utf8')
        self.assertEqual(dt.profile(self.src,name)['start'],2)
        self.assertEqual(dt.sample(self.src,name,['Stkcd'])['records'][0]['Stkcd'],'000001')

    def test_chinese_data_is_not_a_header(self):
        self.file.write_text('name,city\n张三,上海\n李四,北京\n','gb18030')
        self.assertEqual(dt.profile(self.src,self.file.name)['rows'],2)
        self.assertEqual(dt.headers(self.src,self.file.name)['start'],2)
        self.assertNotIn('张三',json.dumps(dt.headers(self.src,self.file.name),ensure_ascii=False))
