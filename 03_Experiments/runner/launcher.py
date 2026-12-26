"""Unified operator entry. No model calls until explicit RUN."""
import subprocess
import headless as dsh
import econ
from batch import select

import menu_ui as ui

def launch():
    from unified_menu import launch as menu
    return menu()

def maintenance():
    choice=ui.ask('维护工具',{'3':'DSH 历史补测','4':'刷新统一成绩','6':'DEV04 v0.3'})
    if choice=='6':
        import dev04
        return dev04.launch()
    if choice in ('3','4'):
        import alignment
        if choice=='4':
            return alignment.refresh()
        _,_,_,_,table=alignment.collect()
        ids=[k for k in alignment.IDS if table[k]['status']=='ready']
        if not ids:
            print('无待补测题')
            return alignment.refresh()
        print('DSH ·',alignment.BATCH,'仅运行',','.join(ids),'，每题上限 1200 秒。')
        args=dsh.preflight('DeepSeek')
        if ui.run_prompt():
            dsh.run('DeepSeek',alignment.BATCH,ids,'run',args)
        return
    raise ValueError('维护选项无效')

def first(agent,name,spec,action):
    from run import PROJECT,root
    if action=='check':
        if agent=='WorkBuddy':
            import workbuddy
            args=workbuddy.preflight()
        elif agent=='DeepSeek':
            dsh.preflight(agent)
        else:
            econ.preflight()
        return
    archive=PROJECT/'05_Archive/Experiments'/agent/(name+'.zip')
    if archive.exists() and not (root/'exports/Compact'/agent/name).is_dir():
        raise ValueError(f'已归档，请换新批次或先恢复原题包。恢复命令为 python -B 05_Archive/Experiments/restore.py {agent} {name}')
    ids=select(spec)
    print(ui.label(agent),name,len(ids),'题',ui.ids(ids),flush=True)
    args=None
    if action=='run':
        if agent=='WorkBuddy':
            import workbuddy
            args=workbuddy.preflight()
            print('网络失败、中断和超时题会归档重跑，重新计费。')
        elif agent=='DeepSeek':
            args=dsh.preflight(agent)
        else:
            econ.preflight()
            print('网络失败和中断题会归档重跑，重新计费。')
            print('本机执行 Python，无系统沙箱，工具摘要可能上传。')
        if not ui.run_prompt():
            return
    if agent in ('DeepSeek','WorkBuddy'):
        dsh.run(agent,name,ids,action,args)
    else:
        econ.main(action,ids,name)

if __name__=='__main__':
    try:
        launch()
    except (OSError,KeyError,RuntimeError,ValueError,subprocess.TimeoutExpired,EOFError) as exc:
        print('未完成  ',exc)
    except KeyboardInterrupt:
        print('已中断。')
