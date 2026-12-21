"""Single writer per batch. Recover only on the next user-authorized run."""
import os
import re
from contextlib import contextmanager
from batch import save
from run import get,digest


@contextmanager
def writer(home):
    home.mkdir(parents=True,exist_ok=True)
    with (home/'.writer.lock').open('a+b') as f:
        if not f.tell():
            f.write(b'0')
            f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('批次正在写入或无法加锁，请检查运行进程。') from exc
        yield  # Closing the descriptor releases the OS lock even on process exit.


def retry_reason(record):
    execution=record.get('execution')
    if execution=='failed' and record.get('failure_type')=='network':
        return 'network'
    if execution in ('interrupted','running'):
        return execution


def archive(home,path):
    """Rename within the same workspace, state last. No deletions or overwrites."""
    k=path.name
    if not re.fullmatch('Q[0-9]+',k):
        raise ValueError('invalid question')
    state=home/(k+'.json')
    record=get(state)
    if record['id']!=k:
        raise ValueError('题号与运行记录不符')
    reason=retry_reason(record)
    if not reason:
        return None
    parent=home/'attempts'/k
    if not parent.resolve().is_relative_to(home.resolve()):
        raise ValueError('invalid archive path')
    parent.mkdir(parents=True,exist_ok=True)
    dest=parent/f"{1+max((int(x.name) for x in parent.iterdir() if x.name.isdigit()),default=0):03}"
    out=path/'output'
    sources=[x for x in home.glob(k+'.*') if x!=state]+[out,state]
    for src in sources:
        if src.is_symlink() or src.resolve().parent!=(path if src==out else home).resolve():
            raise ValueError('unexpected source '+str(src))
    dest.mkdir()
    save(dest/'attempt.json',dict(reason=reason,id=k,state_sha256=digest(state)))
    moved=[]
    try:
        for src in sources:
            target=dest/src.name
            src.rename(target)
            moved.append((src,target))
            if src==out:
                out.mkdir()
    except BaseException:
        for src,target in reversed(moved):
            if src==out and out.exists():
                out.rmdir()  # empty directory created immediately above
            target.rename(src)
        raise
    return dest
