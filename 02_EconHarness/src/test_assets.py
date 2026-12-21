import tempfile,unittest
from assets import scan,index,pack
from core import *
import data_tools as dt

class Projects(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.root=self.base/'study'
        self.p=self.root/'old/x.csv'
        self.p.parent.mkdir(parents=True)
        self.p.write_text('id,value\n000001,2\n000002,\n','utf8')

    def test_existing(self):
        before=catalog(self.root)
        self.assertEqual(scan(self.root)[0]['path'],'old/x.csv')
        self.assertEqual(before,catalog(self.root))
        version=index(self.root)
        self.assertEqual(version,index(self.root))
        self.assertEqual(digest(self.p),before['old/x.csv'])
        self.assertTrue((self.root/'data_raw'/('H1-index-'+version+'.md')).exists())
        self.p.write_text('id\n3','utf8')
        with self.assertRaises(ValueError):
            pack(self.root,version,['old/x.csv'],'task')
        self.assertNotEqual(version,index(self.root))

    def test_assets(self):
        version=index(self.root)
        src=pack(self.root,version,['old/x.csv'],'task')
        self.assertEqual(list(catalog(src/'data')),['old/x.csv'])
        self.assertEqual(dt.sample(src,'old/x.csv',['id'])['records'][0]['id'],'000001')
        self.assertEqual(dt.fields(src,'old/x.csv',['value'])['fields']['value']['missing'],1)
        self.assertTrue(profile(src,'old/x.csv')['cache_hit'])
        (src/'data/old/x.csv').write_text('id\n4','utf8')
        self.assertFalse(profile(src,'old/x.csv')['cache_hit'])
        with self.assertRaises(ValueError):
            profile(src,'../TASK.md')

    def test_workbook(self):
        import pandas as pd
        with pd.ExcelWriter(self.p.with_suffix('.xlsx'),engine='openpyxl') as xf:
            for col in ['alpha','beta']:
                pd.DataFrame({col:[1]}).to_excel(xf,sheet_name=col,index=False)
        src=pack(self.root,index(self.root),['old/x.xlsx'],'task')
        self.assertEqual(dt.sheets(src,'old/x.xlsx')['total'],2)
        self.assertEqual(profile(src,'old/x.xlsx',sheet='beta')['columns'],['beta'])
        self.assertEqual(profile(src,'old/x.xlsx')['columns'],['alpha'])

    def test_context(self):
        src=pack(self.root,index(self.root),['old/x.csv'],'task')
        seen=[]
        def agent(ctx,remaining):
            seen.append(ctx)
            if len(seen)==1:
                return dict(action='call_tool',tool='profile',args={'file':'old/x.csv'})
            if len(seen)<=10:
                return dict(action='call_tool',tool='inventory')
            return dict(action='report_blocker')
        root=start(src,self.base/'runs',agent)
        self.assertNotIn('sample',seen[-1]['tools'])
        self.assertTrue(seen[-1]['observations'])
        self.assertEqual(read(root/'source.json')['inputs'][0]['path'],'old/x.csv')
