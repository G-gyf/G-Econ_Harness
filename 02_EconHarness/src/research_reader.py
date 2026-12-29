"""Expose only the selected read handles to the guarded analysis child."""
import builtins
import io
import os
from pathlib import Path

def install(trial, sources):
    aliases={os.path.normcase(os.path.abspath(trial/'data'/name)):path for name,path in sources.items()}
    def mapped(file):
        if isinstance(file,(str,bytes,os.PathLike)):
            return aliases.get(os.path.normcase(os.path.abspath(os.fsdecode(file))))
    def wrap(original):
        def reader(file,mode='r',*args,**kwargs):
            source=mapped(file)
            if source:
                if not isinstance(mode,str) or any(c in mode for c in '+wax'):
                    raise PermissionError('研究来源只读')
                file=source
            return original(file,mode,*args,**kwargs)
        return reader
    old_stat=os.stat
    path_stat=Path.stat
    path_open=Path.open
    def open_path(self,mode='r',*args,**kwargs):
        if mapped(self):
            return io.open(self,mode,*args,**kwargs)
        return path_open(self,mode,*args,**kwargs)
    def path_info(self,*args,**kwargs):
        actual=mapped(self)
        return path_stat(Path(actual) if actual else self,*args,**kwargs)
    def stat(path,*args,**kwargs):
        return old_stat(mapped(path) or path,*args,**kwargs)
    builtins.open=wrap(builtins.open)
    io.open=wrap(io.open)
    os.stat=stat
    Path.stat=path_info
    Path.open=open_path
