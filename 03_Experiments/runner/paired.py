"""Read-only same-task comparison. Usage: python paired.py validation_v1 all_third"""
import argparse
import json
import re
import subprocess
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / 'reports' / 'compact'


def records(home):
    return {p.stem: json.loads(p.read_text('utf-8-sig')) for p in home.glob('Q*.json')
            if re.fullmatch(r'Q\d+', p.stem)}


def network(r, dsh):
    if r.get('execution') != 'failed':
        return False
    if r.get('failure_type') == 'network':
        return True
    if not dsh:
        return r.get('error') == 'APIConnectionError'
    # Legacy DSH reports only have exit codes. Require evidence from this exact session.
    if not r.get('session'):
        return False
    try:
        raw = subprocess.check_output(['node', str(Path(__file__).with_name('trace.cjs')),
            r['folder'], str(r['started'])], timeout=30, stderr=subprocess.PIPE)
        m = json.loads(raw)['metrics']
        return m.get('session') == r['session'] and m.get('failure_type') == 'network'
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return False


def compare(left, right):
    pairs, excluded, mismatch = [], [], []
    for q in sorted(left.keys() & right.keys()):
        a,b = left[q],right[q]
        if any(x.get('execution') not in ('completed','timeout','failed','interrupted') for x in (a,b)):
            mismatch.append(q)
            continue
        if network(a,False) or network(b,True):
            excluded.append(q)
            continue
        files = [Path(x['folder'])/'task.json' for x in (a,b)]
        if not all(p.is_file() for p in files) or files[0].read_bytes()!=files[1].read_bytes():
            mismatch.append(q)
            continue
        pairs.append((a,b))
    passed = [p for p in pairs if all(x['status']=='auto_ok' for x in p)]
    return dict(network=excluded,unmatched_or_pending=mismatch,
        single_batch=sorted(left.keys() ^ right.keys()),paired=len(pairs),
        passed=[sum(p[i]['status']=='auto_ok' for p in pairs) for i in range(2)],
        failures=[[p[i]['id'] for p in pairs if p[i]['status']!='auto_ok'] for i in range(2)],
        both_passed=len(passed),seconds_both_passed=[round(sum(p[i]['seconds'] for p in passed),3) for i in range(2)])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('econ')
    parser.add_argument('dsh')
    args=parser.parse_args()
    homes=[BASE/'EconHarness'/args.econ,BASE/'DeepSeek'/args.dsh]
    if not all(p.is_dir() for p in homes):
        parser.error('Unknown batch')
    print(json.dumps(compare(*map(records,homes)),indent=2))
