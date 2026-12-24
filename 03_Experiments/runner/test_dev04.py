from dev04 import *
from score_v3 import items as refs
def mock(agent,args,k,d,log,r):
    out=d/'output'
    a=refs[k]['answer'].copy()
    if refs[k]['length']=='长':
        (out/'fig.svg').write_text('<svg/>')
    put(out/'answer.json',a)
    for f in ('report.md','evidence.md','analysis.py'):(out/f).write_text('# test')
    r.update(execution='completed')
def test_collection():
    with tempfile.TemporaryDirectory() as t:
        for k in keys:
            run_one('offline',None,k,Path(t),mock)
            r=read(Path(t)/k/'objective.json')
            assert r['core'] and not r['missing'] and r['objective']==r['maximum'] and r['total'] is None
    doc=(private.parents[1]/'docs/题目.md').read_text('utf8')
    for section in ('题目','参考答案','评分标准'):assert doc.count('### '+section+'\n')==30
if __name__=='__main__':test_collection()
