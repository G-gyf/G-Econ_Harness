"""Independent Course8 question, execution and scoring records."""
from contextlib import contextmanager
from pathlib import Path
import math, copy, hashlib, json, os, re, shutil, tempfile, time, zipfile

import modules_runner as m
import course8_increment as inc


def split(hashes):
    execution, questions, scoring = {}, {}, {}
    for key, value in hashes.items():
        name = Path(key).name
        if ('/public/' in key or '/batch30/daily' in key or
                name in ('manifest.json','tasks.py','tasks16.py','tasks30.py')):
            group = questions
        elif key.startswith('01_Benchmark/') or name in ('course8_grading.py','course8_review.py'):
            group = scoring
        else:
            group = execution
        group[key] = value
    return execution, questions, scoring


def contract(k):
    data = json.dumps(inc.current_inputs(k), sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


def initialize(batch):
    # hashes and version are the unmodified creation-time record.
    execution, questions, scoring = split(batch['hashes'])
    batch.update(execution_hashes=execution, question_hashes=questions,
                 contracts={k:contract(k) for k in batch['ids']},
                 scoring=dict(version=m.VERSION, hashes=scoring))
    return batch


def check(batch, current, *, full=False):
    if 'contracts' not in batch:
        if current != batch['hashes']:
            raise ValueError('旧批次执行指纹不一致，可在操作 5 原批复评，不能跨版本续跑')
        return
    execution, questions, _ = split(current)
    for label, expected, actual in [('执行',batch['execution_hashes'],execution),
                                    ('题包',batch['question_hashes'],questions)]:
        if expected != actual:
            changed = sorted(k for k in expected.keys() | actual.keys() if expected.get(k)!=actual.get(k))
            raise ValueError(label+'指纹变化，请另建批次。'+ '、'.join(Path(k).name for k in changed[:3]))
    if full:
        for k in batch['ids']:
            if batch['contracts'].get(k)!=contract(k):
                raise ValueError(k+' 实际题包指纹变化，请另建批次')


def scoring(current):
    return dict(version=m.VERSION, hashes=split(current)[2])


def needs_update(batch, current):
    return 'contracts' in batch and batch['scoring']!=scoring(current)


def snapshot_code(home, hashes):
    """Content-addressed source bundle, independently verifiable against batch.json."""
    keys = {k:v for k,v in hashes.items() if k.endswith(('.py','.cjs','#PROMPT'))}
    name = hashlib.sha256(json.dumps(keys,sort_keys=True).encode()).hexdigest()
    folder = home/'history'/'code'
    if folder.resolve()!=home.resolve()/'history'/'code':raise ValueError('归档路径异常')
    folder.mkdir(parents=True,exist_ok=True)
    path = folder/(name+'.zip')
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            out = Path(tmp)/'source.zip'
            with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED) as z:
                for key,digest in keys.items():
                    if key.endswith('#PROMPT'):
                        import headless
                        data = headless.PROMPT.encode()
                    else:
                        data = (m.old.project/key).read_bytes()
                    if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('源码指纹已变化 '+key)
                    z.writestr(key,data)
            out.rename(path)
    with zipfile.ZipFile(path) as z:
        if any(hashlib.sha256(z.read(k)).hexdigest()!=v for k,v in keys.items()):
            raise ValueError('源码包校验失败')
    return path.relative_to(home).as_posix()


@contextmanager
def writing(home):
    lock = home/'.course8-write.lock'
    try:
        fd = os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_TEMPORARY',0))
    except (FileExistsError,PermissionError) as err:
        raise ValueError('批次正被写入，请稍后再试') from err
    try:
        yield
    finally:
        os.close(fd)
        if not hasattr(os,'O_TEMPORARY'):lock.unlink()


def atomic_put(path, value):
    temp = path.with_suffix('.json.tmp')
    m.put(temp,value)
    temp.replace(path)


def seal(home,batch,k):
    if 'contracts' not in batch:return
    folder = home/k
    if (folder/'output/answer.json').is_file() and (folder/'objective.json').is_file():
        batch.setdefault('submitted',{})[k] = inc.digest(folder)
        atomic_put(home/'batch.json',batch)


def validate(home,batch):
    if (batch['agent']!=home.parent.name or len(set(batch['ids']))!=len(batch['ids'])
            or any(k not in m.tasks for k in batch['ids'])):
        raise ValueError('批次模型或题号异常')
    inc.verify(home,batch)
    state = {}
    for k in batch['ids']:
        d = home/k
        if not d.exists():continue
        if d.resolve()!=home.resolve()/k:raise ValueError('题目目录异常')
        rec = m.read(d/'run.json')
        if rec.get('execution')=='running' or rec.get('id')!=k or rec.get('agent')!=batch['agent']:
            raise ValueError(k+' 运行中或记录异常')
        state[k] = (m.sha(d/'run.json'),inc.submission_hash(d/'output'),
                    m.sha(d/'objective.json') if (d/'objective.json').exists() else None)
    return state


def equivalent(old, score):
    # Linear algebra can vary in its last digits. Require exact grading decisions.
    def same(a,b):
        if type(a)!=type(b):return False
        if isinstance(a,dict):return a.keys()==b.keys() and all(same(a[k],b[k]) for k in a)
        if isinstance(a,list):return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
        if isinstance(a,float):return math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10)
        return a==b
    score=json.loads(json.dumps(score,allow_nan=False))
    return old.keys()==score.keys() and all(
        same(old[k],score[k]) if k in ('notes','process') else old[k]==score[k] for k in old)


def update(home, batch, *, display=True, allow_pending=False, check_stage=None):
    """Regrade saved answers without invoking an adapter or executing submissions."""
    import course8_resume as c
    with writing(home):
        if m.read(home/'batch.json')!=batch:raise ValueError('批次状态已变化')
        before = validate(home,batch)
        current = m.hashes(batch['agent'])
        new = copy.deepcopy(batch)
        new['scoring'] = scoring(current)
        observed = {m.read(home/k/'objective.json').get('version') for k in before if before[k][2]}
        observed.discard(None)
        previous = (next(iter(observed)) if len(observed)==1 else 'mixed' if observed else
                    batch.get('scoring',{}).get('version') or batch.get('version') or 'legacy')
        if not re.fullmatch(r'[a-zA-Z0-9_.-]+',previous) or previous.startswith('.'):
            raise ValueError('评分版本异常')
        archive = home/'history'/previous/str(time.time_ns())
        if archive.resolve()!=home.resolve()/archive.relative_to(home):raise ValueError('归档路径异常')
        with tempfile.TemporaryDirectory(dir=home,prefix='.regrade-') as tmp:
            stage = Path(tmp)/home.name
            stage.mkdir()
            changes = []
            for k in before:
                d = home/k
                target = stage/k
                shutil.copytree(d,target)
                rec = m.read(d/'run.json')
                if not (d/'output/answer.json').is_file():
                    if not (d/'objective.json').is_file():continue
                    prior=m.read(d/'objective.json')
                    if not prior.get('version'):continue
                    if (prior.get('status') not in ('review','execution_zero') or prior.get('subtotal') not in (None,0)
                            or not c.failed_without_delivery(rec)):
                        raise ValueError(k+' 缺失原卷，禁止覆盖旧分数')
                    score=dict(status='execution_zero',task_id=k,version=m.VERSION,total=None,
                               pending=[],detail='未交付有效答卷，按执行失败计零')
                else:
                    score = m.regrade_saved(k,target/'output',rec)
                if '无法匹配原始题包指纹，禁止跨题版复评' in (score.get('pending') or []):
                    raise ValueError(k+' 题包指纹不匹配')
                if allow_pending and score.get('status')=='wrong_task' and score.get('subtotal') is None:
                    declared=m.read(d/'output/answer.json').get('task_id')
                    if declared and declared!=k:
                        score=dict(score,status='review',pending=[f'交卷题号不符：{str(declared)[:30]}，应为 {k}'],
                                   original_status='wrong_task')
                pending=allow_pending and score.get('status')=='review' and bool(score.get('pending'))
                zero=(score.get('status')=='execution_zero' and c.failed_without_delivery(rec)
                      and not (d/'output/answer.json').is_file())
                if (score.get('version')!=m.VERSION or score.get('task_id')!=k
                        or (not zero and score.get('status') not in ('draft','review'))
                        or (not zero and not pending and (score.get('missing') or score.get('subtotal') is None))):
                    raise ValueError(k+' 复评未通过，保留当前成绩 '+str(score.get('detail',score.get('pending',''))))
                op = target/'objective.json'
                if op.exists() and equivalent(m.read(op),score):continue
                m.put(op,score)
                changes.append(k)
                section = 'inherited' if k in batch.get('inherited',{}) else 'submitted'
                new.setdefault(section,{})[k] = inc.digest(target)
            c.report(stage,new,display=False)
            if m.read(stage/'summary.json').get('version_conflict'):
                raise ValueError('复评后评分版本冲突，保留当前成绩')
            if check_stage is not None:
                check_stage(home,stage)
            if (validate(home,batch)!=before or m.read(home/'batch.json')!=batch
                    or m.hashes(batch['agent'])!=current):
                raise ValueError('复评期间代码或记录变化，未更新')
            if not changes and new==batch:
                atomic_put(home/'summary.json',m.read(stage/'summary.json'))
                if display:print('成绩一致，无需重复归档')
            else:
                new['scoring_code'] = snapshot_code(home,new['scoring']['hashes'])
                m.put(stage/'batch.json',new)
                archive.mkdir(parents=True,exist_ok=False)
                names = ['batch.json','summary.json','reviewed_summary.json']
                for k in before:
                    names.append(k+'/objective.json')
                    reviews = home/k/'reviews'
                    if reviews.is_dir():shutil.copytree(reviews,archive/k/'reviews')
                for name in names:
                    if (home/name).is_file():
                        target = archive/name
                        target.parent.mkdir(exist_ok=True,parents=True)
                        shutil.copy2(home/name,target)
                        if m.sha(target)!=m.sha(home/name):raise ValueError('成绩归档校验失败')
                m.put(archive/'manifest.json',m.files(archive))
                written = []
                try:
                    for name in [k+'/objective.json' for k in changes]+['summary.json','batch.json']:
                        (stage/name).replace(home/name)
                        written.append(name)
                    inc.verify(home,new)
                except BaseException:
                    for name in reversed(written):
                        if (archive/name).exists():shutil.copy2(archive/name,home/name)
                        else:(home/name).unlink()
                    raise
                if display:print('旧成绩归档',archive.relative_to(home),'· 更新',len(changes),'题')
        if display:c.report(home,new,save=False)
        return new

