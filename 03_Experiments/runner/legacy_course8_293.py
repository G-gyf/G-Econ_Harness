"""Separate replay only: v1 question contracts cannot be migrated to v2."""
import modules_runner as m
import judge8
dest=m.BASE/'reports/Course8_v293'
for h in m.RESULTS.glob('*/pilot_1'):
    b=m.read(h/'batch.json')
    assert b['version']=='course8-v1'
    for k,v in b['hashes'].items():
        if k.startswith('01_Benchmark/') and not k.endswith('/public/PROTOCOL.md'):
            assert m.sha(m.old.project/k)==v,k
    data={}
    for k in b['ids']:
        d=h/k
        r=m.read(d/'run.json')
        assert r['agent']==h.parent.name and r['execution']=='completed' and r['id']==k
        assert all(m.sha(m.DATA/n[5:])==v for n,v in r['inputs'].items() if n.startswith('data/'))
        old=m.read(d/'objective.json')
        result=judge8.score(k,d/'output')
        data[k]=dict(old=old.get('subtotal'),new=result.get('subtotal'),same=old==result,score=result)
    m.put(dest/('legacy-'+h.parent.name+'.json'),data)
    print(h.parent.name,len(data),sum(v['same'] for v in data.values()),[(k,v['old'],v['new']) for k,v in data.items() if v['old']!=v['new']])
