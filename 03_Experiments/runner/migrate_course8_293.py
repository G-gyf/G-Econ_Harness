"""Migrate saved Course8 deliveries only, preserving historical execution."""
import json,sys,zipfile,hashlib,csv
import course8_resume as c
import course8_versions as v
m=c.m
dest=m.BASE/'reports/Course8_v293'
def migrate():
    if m.VERSION!='course8-v2.9.3':raise RuntimeError(m.VERSION)
    original=m.read(dest/'before.json')
    with zipfile.ZipFile(dest/'before.zip') as z:
        assert all(hashlib.sha256(z.read(k)).hexdigest()==s for k,s in original.items())
    homes=[p.parent for p in sorted(m.RESULTS.glob('*/*/batch.json'))]
    homes.sort(key=lambda h:(h.name!='pilot_71',h.name!='pilot_6'))
    for h in homes:
        path=dest/(h.parent.name+'_'+h.name+'.json')
        if path.exists() and m.read(path)['state']=='updated':continue
        batch=m.read(h/'batch.json')
        info=dict(agent=h.parent.name,batch=h.name,planned=len(batch['ids']),state='held')
        try:
            before=v.validate(h,batch)
            keys=[k for k in before if (h/k/'output/answer.json').is_file()]
            info.update(records=len(before),answers=len(keys),missing=[k for k in before if k not in keys])
            if not keys:raise ValueError('无可复评原卷')
            for p in [h/'batch.json',h/'summary.json',*(h/k/'objective.json' for k in before)]:
                if (m.sha(p) if p.exists() else None)!=original.get(p.relative_to(m.old.project).as_posix()):
                    raise ValueError('备份后发生变动 '+str(p))
            archives=set(h.glob('history/*/*/manifest.json'))
            new=v.update(h,batch,display=False,allow_pending=True)
            after=v.validate(h,new)
            assert {k:x[:2] for k,x in before.items()}=={k:x[:2] for k,x in after.items()}
            assert all(batch.get(k)==new.get(k) for k in ['version','execution_hashes','contracts','question_hashes','hashes','source_code'])
            summary=m.read(h/'summary.json')
            assert summary['scoring_version']==m.VERSION and not summary['version_conflict']
            archive,=set(h.glob('history/*/*/manifest.json'))-archives
            assert all(m.sha(archive.parent/p)==s for p,s in m.read(archive).items())
            info.update(state='updated',archive=archive.parent.relative_to(h).as_posix(),mean=summary['mean'],
                        counted=summary['evaluated'],review=summary['review'],zero=summary['execution_zeros'],
                        retry=summary['retry'],hashes=after)
        except ValueError as e:
            info['reason']=str(e)
        m.put(path,info)
        print(h.parent.name,h.name,info['state'],info.get('reason',''),info.get('counted'),info.get('review'),flush=True)
if __name__=='__main__':migrate()
