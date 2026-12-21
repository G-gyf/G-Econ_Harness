from compact import *
from run import base,p,grade,gold
reviews=get(p/'review.json')
assert {int(r['id'][1:]) for r in reviews if r['kind']=='研究判断'}==set(DECISIONS)
items=[]
for r in reviews:
    k=r['id']
    x=public(k)
    assert set(x)=={'id','instruction','research','submission'}
    assert 'x-decimals' not in json.dumps(x) and x['submission']['schema']['required']==tasks[k]['schema']['required']
    question=render(k).split('## 研究需求\n\n')[1].replace('## 交付协议','交付协议')
    items.append(dict(id=k,module=r['module'],question=question,points=[r['kind']+' · '+r['goal'],*r['checks'],'资料组 · '+tasks[k]['pack']]))
h=(base/'DEV03_题目审阅.html').read_text('utf8')
h=h[:h.index('const data=')]+'const data='+json.dumps(items,ensure_ascii=False)+", version='"+version()[:16]+"',key='dev03-compact-'+version,$=id=>document.getElementById(id);\n"+h[h.index('const el='):]
h=h.replace('DEV03　/　第一层开发集','DEV03　/　CLI 精简版 · 评测者审阅').replace('单题范围和交付要求在左栏。','左栏是公开题面，中栏仅供评测者。').replace('DEV03_题目审阅_', 'DEV03_CLI_题目审阅_')
(base/'DEV03_CLI_题目审阅.html').write_text(h,'utf8')
if __name__=='__main__':
    for k in tasks:
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/k
            pack_one(k,folder)
            assert {x.name for x in folder.iterdir()}=={'TASK.md','task.json','output','data'}
            r=reviews[int(k[1:])-1]
            ans=dict(gold[k],**{x:x for x in r['free']})
            if k=='Q18':ans.update(primary='F050201B',alternative='F050202B')
            out=folder/'output'
            (out/'answer.json').write_text(json.dumps(ans),'utf8')
            for f in tasks[k]['outputs'].get('tables',[]):shutil.copyfile(p/Path(f).name,folder/f)
            result=grade(folder)
            assert not result['format'] and not result['wrong'] and 'evidence' in result['missing'],k
    print('100 compact packs, schemas, scoring and 35 decision prompts OK')
