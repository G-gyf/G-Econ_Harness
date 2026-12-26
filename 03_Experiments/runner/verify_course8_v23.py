"""Read-only pilot-2 output grading against the separate sensitivity study."""
import csv
import json
import statistics
import modules_runner as runner
from judge23 import finalize, REGULAR, score, VERSION

reports = runner.BASE / 'reports'
audit = runner.read(reports/'Course8_Pilot2_v22/audit.json')
with (reports/'Course8_Pilot2_B2018/details.csv').open(encoding='utf-8-sig') as f:
    expected = {r['模型']+'/'+r['题号']:r for r in csv.DictReader(f) if r['方案']=='B'}
assert set(audit)==set(expected) and len(expected)==32
results = {}
errors = []
for name,row in expected.items():
    agent,k = name.split('/')
    b = score(k,runner.RESULTS/agent/'pilot-2'/k/'output')
    assert b['version']==VERSION and b['total'] is None
    assert b['maximum']==90+int(k in REGULAR)
    for prefix,col in [('条件.','条件满分'),('主口径.','主口径满分')]:
        assert abs(sum(w for c,(w,v) in b['points'].items() if c.startswith(prefix))-float(row[col]))<1e-7
    s = finalize(b,audit[name]['updated']['reproduction'])
    error = abs(s['total']-float(row['百分制']))
    errors.append(error)
    print(name,s['total'],error,flush=True)
    assert error<1e-6 and abs(s['raw_total']-float(row['原始分']))<1e-6
    assert abs(finalize(b,[0,0,0])['total']-(b['subtotal']+b['format_score'])*100/b['raw_maximum'])<1e-7
    results[name] = s
for model in ('DeepSeek','WorkBuddy'):
    print(model,statistics.mean(s['total'] for name,s in results.items() if name.startswith(model)))
print('PASS',len(results),'max error',max(errors))
dest = reports/'Course8_Pilot2_v23'
dest.mkdir(exist_ok=True)
runner.put(dest/'audit.json',results)
