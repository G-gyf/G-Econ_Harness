"""Index ZIP inputs without unpacking the working folder."""
import os
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path, PureWindowsPath

LIMIT = 2 * 1024**3


def member_name(info):
    name = info.orig_filename
    if not info.flag_bits & 0x800 and not name.isascii():
        try:
            name = name.encode('cp437').decode('gbk')
        except UnicodeError:
            pass
    parts = name.replace('\\', '/').split('/')
    for part in parts:
        if (not part or part.startswith(('.', '~$')) or part.endswith((' ', '.'))
                or PureWindowsPath(part).is_reserved() or part == '__MACOSX'
                or any(c in '<>:"|?*' or ord(c) < 32 for c in part)):
            return None
    return '/'.join(parts)


def stamp(path):
    st = path.stat()
    return st.st_size, st.st_mtime_ns, st.st_ino


class Source:
    """Keep the logical filename in conversation records, hash the cached bytes."""
    def __init__(self, logical, cached):
        self.logical = logical
        self.open = cached.open

    def __str__(self):
        return str(self.logical)


class Archives:
    def __init__(self):
        self.entries = {}
        self.groups = {}
        self.warnings = []
        self.cache = {}
        self.lock = threading.Lock()
        self.temp = None

    def index(self, base, path, allowed):
        key = path.relative_to(base).as_posix()
        found = {}
        seen = set()
        skipped = 0
        try:
            version = stamp(path)
            with zipfile.ZipFile(path) as archive:
                for i, info in enumerate(archive.infolist()):
                    if info.is_dir():
                        continue
                    name = member_name(info)
                    if not name or not allowed(Path(name)):
                        continue
                    if (info.flag_bits & 1 or info.file_size > LIMIT or
                            name.casefold() in seen or info.external_attr >> 28 == 10):
                        skipped += 1
                        continue
                    seen.add(name.casefold())
                    found[key + '/' + name] = (key, version, i, info.CRC, info.file_size)
        except (OSError, zipfile.BadZipFile, ValueError, NotImplementedError) as exc:
            self.warnings.append(f'{key} 无法读取 ZIP（{exc}）')
            return {}
        if not found:
            self.warnings.append(f'{key} 没有可读取的数据文件')
        else:
            self.groups[key] = len(found)
        if skipped:
            self.warnings.append(f'{key} 跳过 {skipped} 个加密、重复、链接或超过 2 GiB 的文件')
        self.entries.update(found)
        return {n: entry[-1] for n, entry in found.items()}

    def extract(self, base, name):
        key, version, index, crc, size = self.entries[name]
        path = base / key
        with self.lock:
            if path.is_symlink() or not path.resolve().is_relative_to(base) or stamp(path) != version:
                raise ValueError('压缩包已变化，请刷新文件夹')
            if name in self.cache:
                return self.cache[name]
            if self.temp is None:
                self.temp = tempfile.TemporaryDirectory(prefix='econzip-')
            target = Path(tempfile.mkdtemp(dir=self.temp.name)) / Path(name).name
            with zipfile.ZipFile(path) as archive:
                info = archive.infolist()[index]
                if (info.CRC, info.file_size, member_name(info)) != (crc, size, name[len(key)+1:]):
                    raise ValueError('压缩包已变化，请刷新文件夹')
                with archive.open(info) as src, target.open('xb') as dest:
                    shutil.copyfileobj(src, dest, 1024**2)
            if target.stat().st_size != size:
                raise ValueError('解压长度异常，请检查压缩包')
            self.cache[name] = target
            return target
