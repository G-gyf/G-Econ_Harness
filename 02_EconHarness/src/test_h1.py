import unittest,tempfile
from h1 import *

class Tests(unittest.TestCase):
    def test_loop(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            sample=demo(base)
            self.assertEqual(check(sample/'output'),{'mean':4})
            codes=iter(["raise ValueError('retry')",DEMO])
            retry=run(sample,base,lambda c,t:next(codes))
            self.assertEqual(read(retry/'state.json')['rounds'],2)
            self.assertEqual(check(retry/'output'),{'mean':4})
            fail=run(sample,base,lambda c,t:'pass',rounds=1)
            self.assertEqual(read(fail/'state.json')['status'],'incomplete')
            self.assertFalse((fail/'output/answer.json').exists())
    def test_project(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'study'
            init(p)
            self.assertTrue((p/'data_raw').is_dir())
            with self.assertRaises(FileExistsError):
                init(p)
