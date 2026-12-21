from run import *
import tempfile,subprocess,csv
assert len(tasks)==len(gold)==100
for r in get(p/'review.json'):
 k=r['id'];t=tasks[k];a=dict(gold[k],**{j:j for j in r['free']})
 if k=='Q18':a.update(primary='F050201B',alternative='F050202B')
 assert not score(k,a)['format'] and not score(k,a)['wrong'],k
 assert all(digest(f)==get(p/'hashes.json')[f.name] for f in files(t,'txt'))
 for j in a:
  bad=dict(a);del bad[j];assert j in score(k,bad)['format']
with tempfile.TemporaryDirectory() as tmp:
 d=pack('Q100',parent=Path(tmp));out=d/'output'
 (out/'answer.json').write_text(json.dumps(gold['Q100']))
 for n in ['stats.csv','panel.csv']:shutil.copyfile(p/n,out/n)
 assert grade(d)['missing']==['evidence','code'] and not grade(d)['wrong']
 (out/'panel.csv').write_text('error')
 assert grade(d)['wrong']
h=read(base/'DEV03_题目审阅.html')
subprocess.run(['node','--check'],input=h.split('<script>')[1].split('</script>')[0].encode(),check=True)
print('100 contract tests, pack and negative checks OK')
