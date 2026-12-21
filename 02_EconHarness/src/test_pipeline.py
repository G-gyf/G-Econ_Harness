import tempfile,unittest
from core import *
from pipeline import load_dataset,filter_rows,merge_datasets,fetch,registry

def inputs(src):
    (src/'data').mkdir(parents=True)
    (src/'data/a.csv').write_text('id,year,assets\n000001,2024,100\n000002,2024,200\n000003,2023,70\n000004,,80\n','utf8')
    (src/'data/b.csv').write_text('id,year,debt\n000001,2024,30\n000003,2023,15\n','utf8')
    (src/'TASK.md').write_text('2024 debt coverage','utf8')
    save(src/'task.json',{'submission':{}})

def actions():
    steps=[dict(tool='load_dataset',args=dict(file='a.csv',name='A')),
           dict(tool='load_dataset',args=dict(file='b.csv',name='B')),
           dict(tool='filter_rows',args=dict(source='A',name='recent',column='year',op='eq',value=2024,numeric=True,missing='drop')),
           dict(tool='merge_datasets',args=dict(left='recent',right='B',name='panel',keys=['id','year'],how='left',relationship='1:1'))]
    code="""import json
from pathlib import Path
df=tables['panel']
df.to_csv('output/panel.csv',index=False)
answer=dict(ids=df.id.tolist(),missing=int(df.debt.isna().sum()))
Path('output/answer.json').write_text(json.dumps(answer),'utf8')
Path('output/evidence.md').write_text('2024, left join by id and year, count absent debt','utf8')
"""
    return scripted([dict(action='execute_plan',steps=steps),dict(action='run_code',datasets=['panel'],code=code),dict(action='finish')])

class Pipeline(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.src=self.base/'task'
        inputs(self.src)

    def test_portable(self):
        p=start(self.src,self.base,actions(),replay=True)
        self.assertEqual(read(p/'state.json')['status'],'checked')
        self.assertEqual(check(p/'output'),dict(ids=['000001','000002'],missing=1))
        self.assertEqual(digest(p/'output/panel.csv'),digest(p/'replay-3/output/panel.csv'))
        self.assertNotIn(str(p),(p/'output/analysis.py').read_text('utf8'))
        self.assertEqual(registry(p)['panel']['left_unmatched'],1)
        self.assertEqual(registry(p)['recent']['removed'],2)

    def test_join(self):
        p=self.src
        load_dataset(p,'a.csv','a')
        load_dataset(p,'b.csv','b')
        with self.assertRaises(ValueError):
            merge_datasets(p,'a','b','bad',['year'],'left','1:1')
        merge_datasets(p,'a','b','ok',['id'],'inner','1:1')
        self.assertEqual(len(fetch(p,'ok')),2)
        with self.assertRaises(ValueError):
            merge_datasets(p,'a','b','ok',['id'],'inner','1:1')
        filter_rows(p,'a','y','year','eq',2024,True,'drop')
        with self.assertRaises(ValueError):
            merge_datasets(p,'y','b','bad',['year'],'left','1:1')
        self.assertNotIn('bad',registry(p))

    def test_filter(self):
        p=self.src
        load_dataset(p,'a.csv','a')
        with self.assertRaises(ValueError):
            filter_rows(p,'a','bad','year','gt',2023,True,'error')
        filter_rows(p,'a','kept','year','ge',2024,True,'keep')
        self.assertEqual(len(fetch(p,'kept')),3)
        filter_rows(p,'a','subset','id','in',['000001'],False,'drop')
        self.assertEqual(len(fetch(p,'subset')),1)
        (p/'frames/d1.parquet').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            fetch(p,'a')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        src=Path(folder)
        inputs(src)
        p=start(src,Path(__file__).parent/'runs',actions(),replay=True)
        print(p.name,read(p/'state.json')['status'])

