"""Run the paired pilot without changing the default launcher or historical scores."""
import csv,os,runpy,sys,time
import econ
from batch import summarize
from run import p,root,get

home=p/'reports/compact/EconHarness'
comparison=home/'pilot_v5a_comparison'
def run_batch(name,ids,enabled):
    os.environ['ECON_INDEPENDENT_REVIEW']='1' if enabled else '0'
    print(name,'独立审稿', '开' if enabled else '关', ','.join(ids),flush=True)
    folder=home/name
    econ.main('prepare',ids,name)
    for k in ids:
        report=folder/(k+'.json')
        if not report.exists():
            continue
        row=get(report)
        if row.get('execution')=='completed':
            continue
        if row.get('error') not in ('APIConnectionError','APITimeoutError'):
            raise RuntimeError(f'{k} 记录尚未完成，请检查运行状态，保留现场')
        backup=folder/'attempts'/str(time.time_ns())
        backup.mkdir(parents=True)
        path=root/'exports/Compact/EconHarness'/name/k
        path.rename(backup/k)
        for file in folder.glob(k+'.*'):
            file.rename(backup/file.name)
        summarize(folder)
    econ.main('run',ids,name)
    for k in ids:
        report=folder/(k+'.json')
        if not report.exists() or get(report).get('execution')!='completed':
            raise RuntimeError(f'{name} 未完成，检查网络后重新启动本入口。')
        review=get(folder/(k+'.state.json')).get('independent_review')
        if enabled != bool(review):
            raise RuntimeError(f'{name} {k} 审稿状态异常')
        if review and review['verdict']=='unavailable':
            print(k,'审稿调用失败，保留原答案，不能纳入有效审稿配对')

def main():
    with (home/'pilot_v5a/summary.csv').open(encoding='utf-8-sig') as f:
        ids=[r['id'] for r in csv.DictReader(f)]
    m=get(comparison/'scope_changes.json')
    assert len(set(ids))==len(ids)==25 and set(m['rerun'])==set(ids)&set(m['exclude_vs_v4'])
    assert econ.compact.version()==m['new_version']
    print('V5b 独立审稿 25 题，完成后关闭并补跑 V5a 4 题。调用付费模型并在本机执行代码。')
    if '--check' in sys.argv:
        econ.preflight()
        return
    if '--confirm-live' not in sys.argv and input('输入 RUN 开始 > ').strip()!='RUN':
        return
    try:
        run_batch('pilot_v5b',ids,True)
        run_batch('pilot_v5a_scope2',m['rerun'],False)
        runpy.run_path(str(comparison/'compare.py'))
        with (comparison/'pilot_v5a_updated.csv').open(encoding='utf-8-sig') as f:
            a={row['id']:row for row in csv.DictReader(f)}
        with (comparison/'paired_v5a_v5b.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f)
            w.writerow(['id','a_status','b_status','review_verdict','eligible','review_seconds','review_tokens','a_seconds','b_seconds','a_tokens','b_tokens'])
            for k in ids:
                b=get(home/'pilot_v5b'/(k+'.json'))
                review=get(home/'pilot_v5b'/(k+'.state.json'))['independent_review']
                eligible=review['verdict']!='unavailable' and all(row['status'] in ('auto_ok','issues') for row in (a[k],b))
                w.writerow([k,a[k]['status'],b['status'],review['verdict'],eligible,review['seconds'],review['tokens'],
                            a[k]['seconds'],b['seconds'],a[k]['totalTokens'],b.get('totalTokens')])
        print('已更新',comparison/'pilot_v5a_updated.csv')
    finally:
        os.environ.pop('ECON_INDEPENDENT_REVIEW',None)

if __name__=='__main__':
    main()
