"""Test the active production route, not the independent offline prototype."""
from pathlib import Path
import sys,unittest
import modules_runner as m
from course8_grading import CURRENT,ENGINES
import judge30
sys.path.insert(0,str(m.BASE/'analysis'))
import test_review_methods as tests
def production_review(k,folder):
    b=CURRENT.score(k,folder)
    if 'provisional' in b:
        assert b['status']=='review' and b.get('subtotal') is None
        return dict(b,status='partial')
    return b
tests.review=production_review
class Rules(tests.TestMethods):
    def test_route(self):
        score=m.grade_saved('T20',self.p)
        self.assertEqual(score['version'],'course8-v2.9.4')
        self.assertEqual(score['subtotal'],83.55)
        self.assertIsNone(judge30.provisional_source.get())
        old=ENGINES['course8-v2.9.2'].score('T20',self.p)
        self.assertEqual(old['pending'],['其他来源需核对'])
        self.assertEqual(CURRENT.finalize(score,[1,3,3])['version'],CURRENT.VERSION)
if __name__=='__main__':unittest.main()
