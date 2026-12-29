"""Bound scratch storage in the desktop's dedicated worker process."""
from contextlib import contextmanager
from pathlib import Path
import json
import re
import shutil


def check_space(folder, required):
    free = shutil.disk_usage(folder).free
    need = required + 1024**3
    if free < need:
        raise OSError(f'研究盘空间不足，含 1 GiB 预留需 {need/1024**3:.2f} GiB，'
                      f'当前可用 {free/1024**3:.2f} GiB。请减少勾选文件或清理磁盘。')


def input_size(folder):
    return sum(p.stat().st_size for p in folder.rglob('*') if p.is_file())


class TrialStorage:
    """Only intercept core's data copies. Never link writable trials to original inputs."""
    def __init__(self, runs, catalog):
        self.runs = runs.resolve()
        self.catalog = catalog
        self.scratch = None

    def __getattr__(self, name):
        return getattr(shutil, name)

    def clear(self):
        if self.scratch is not None:
            if self.scratch.resolve() != self.scratch:
                raise ValueError('试跑输入路径已改变')
            shutil.rmtree(self.scratch)
            self.scratch = None

    def copytree(self, src, dst, *args, **kwargs):
        src, dst = Path(src).absolute(), Path(dst).absolute()
        if not (src.name == dst.name == 'data' and src.parent.parent == self.runs
                and dst.parent.parent == src.parent
                and re.fullmatch(r'(trial|optional|replay)-[0-9]+', dst.parent.name)):
            return shutil.copytree(src, dst, *args, **kwargs)
        if src.resolve() != src or dst.resolve() != dst or dst.exists():
            raise ValueError('试跑输入路径不安全或已存在')
        dst.parent.mkdir(exist_ok=True)
        if self.scratch is not None:
            if self.scratch.resolve() != self.scratch or self.scratch.parents[1] != src.parent:
                raise ValueError('试跑输入来源已改变')
            expected = json.loads((src.parent/'inputs.json').read_text('utf8'))
            if self.catalog(self.scratch) == expected:
                check_space(src, 0)
                self.scratch.rename(dst)
                self.scratch = dst
                return dst
            self.clear()
        check_space(src, input_size(src))
        dst.mkdir()
        self.scratch = dst
        try:
            return shutil.copytree(src, dst, dirs_exist_ok=True)
        except BaseException:
            self.clear()
            raise


@contextmanager
def desktop_worker(core, runs, execute):
    # Each runner invocation owns its process. Do not patch Python's global shutil.
    previous = core.shutil, core.execute
    storage = TrialStorage(runs, core.catalog)
    core.shutil, core.execute = storage, execute
    try:
        yield
    finally:
        core.shutil, core.execute = previous
        storage.clear()
