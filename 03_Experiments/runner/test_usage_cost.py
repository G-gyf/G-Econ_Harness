import unittest
from usage_cost import summarize_usage


class Usage(unittest.TestCase):
    model='deepseek-v4-flash'
    row=dict(prompt_tokens=100,completion_tokens=100,total_tokens=200,
             prompt_cache_hit_tokens=75,prompt_cache_miss_tokens=25,
             completion_tokens_details=dict(reasoning_tokens=80))

    def test_totals(self):
        r=summarize_usage([self.row]*2,self.model)
        self.assertEqual(r['reasoningTokens'],160)
        self.assertEqual(r['estimatedCnyOffPeak'],0.000853)
        self.assertEqual(r['estimatedCnyPeak'],0.001706)
        self.assertEqual(r['totalTokens'],400)

    def test_unknown(self):
        for usage in ([None,self.row],[dict(self.row,prompt_cache_miss_tokens=0)],
                      [dict(self.row,api_model='other')],[]):
            self.assertNotIn('estimatedCnyPeak',summarize_usage(usage,self.model))
        r=summarize_usage([dict(self.row,completion_tokens_details=None)],self.model)
        self.assertNotIn('reasoningTokens',r)
        self.assertIn('estimatedCnyPeak',r)

    def test_export(self):
        import csv,json,tempfile
        from pathlib import Path
        from econ import metrics,summarize
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            d=home/'run'
            d.mkdir()
            (d/'trace.jsonl').write_text(json.dumps(dict(event='recovered',reason='dsml_empty_params')),'utf8')
            entry=dict(unit_review={'x':dict(conflict={})},candidate_revision=dict(reason_source='missing'))
            state=dict(usage=[self.row],lineage=[entry],rounds=1,status='checked')
            (d/'state.json').write_text(json.dumps(state),'utf8')
            (d/'config.json').write_text(json.dumps(dict(model=self.model)),'utf8')
            record=dict(id='Q01',status='auto_ok',budget=1200,seconds=5)
            metrics(d,home,record)
            (home/'Q01.json').write_text(json.dumps(record),'utf8')
            summarize(home)
            with (home/'summary.csv').open(encoding='utf-8-sig') as fp:
                row=next(csv.DictReader(fp))
            self.assertEqual(row['reasoningTokens'],'80')
            self.assertEqual(row['inspections'],'0')
            self.assertEqual(row['after_candidate_model_s'],'')
            self.assertEqual(row['source_flags'],'0')
            self.assertEqual(row['after_candidate_tokens'],'')
            self.assertEqual(float(row['estimatedCnyPeak']),0.000853)
            for key in ('unit_conflicts','dsml_empty_recovered','unexplained_revisions'):
                self.assertEqual(row[key],'1')


    def test_post_candidate_usage(self):
        import json,tempfile
        from pathlib import Path
        from econ import metrics
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            d=home/'run'
            d.mkdir()
            events=[dict(event='response',round=1,tokens=200,duration=11),
                    dict(event='completion_review',ready=True,round=1,remaining_s=1188),
                    dict(event='response',round=2,tokens=200,duration=3)]
            (d/'trace.jsonl').write_text('\n'.join(map(json.dumps,events)),'utf8')
            state=dict(usage=[self.row,self.row],rounds=2,status='checked')
            (d/'state.json').write_text(json.dumps(state),'utf8')
            (d/'config.json').write_text(json.dumps(dict(model=self.model)),'utf8')
            record=dict(id='Q01',status='auto_ok',budget=1200,seconds=17)
            metrics(d,home,record)
            self.assertEqual(record['after_candidate_tokens'],200)
            self.assertEqual(record['after_candidate_s'],5)
            self.assertEqual(record['after_candidate_model_s'],3)
