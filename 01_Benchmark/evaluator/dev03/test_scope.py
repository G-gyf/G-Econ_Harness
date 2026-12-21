from pathlib import Path
from compact import tasks,public,render,version
from run import gold,p,base,read
from scope_rules import revise
from copy import deepcopy
from presentation import full
import json
copy=deepcopy(tasks)
revise(copy)
assert copy==tasks
assert list(tasks)==[f'Q{i:02}' for i in range(1,101)]
index=read(base/'题目索引.md')
def items(file):
    txt=read(base/file).split('const data=',1)[1]
    return {x['id']:x['question'] for x in json.JSONDecoder().raw_decode(txt)[0]}
standard=items('DEV03_题目审阅.html')
cli=items('DEV03_CLI_题目审阅.html')
for k,t in tasks.items():
    x=public(k)
    assert t['scope']==x['research']['scope'] and t['scope'] in render(k)
    assert full(t)==standard[k] and full(t) in index
    assert render(k).split('## 研究需求\n\n')[1].replace('## 交付协议','交付协议')==cli[k]
    assert x['instruction'].count('禁止联网')==1
    assert '企业基本信息取同日快照' not in t['scope']
    if k in ('Q09','Q30','Q38','Q47'):
        assert '含上市前历史记录' in t['scope']
    if k in ('Q22','Q26','Q29','Q45','Q95','Q96','Q99','Q100'):
        assert '含上市前历史记录' not in t['scope']
assert gold['Q38']['count']==880 and gold['Q100']['rows']==863
print('100 scopes, both HTML views, index and regeneration verified',version())
