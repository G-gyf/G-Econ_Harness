"""Unified operator entry. No model calls until explicit RUN."""
import subprocess
import headless as dsh
import econ
from batch import select

def launch():
    print('1 第一层 · DEV03（100题）   2 第二层 · 课程八模块   0 旧版与维护')
    layer=input('选择题库 > ').strip()
    if layer=='0':
        return maintenance()
    if layer not in ('1','2'):raise ValueError('题库无效')
    agent={'1':'DeepSeek','2':'WorkBuddy','3':'EconHarness'}[input('1 DSH   2 WorkBuddy   3 Econ_harness > ').strip()]
    prompt=('1 运行或续跑   2 生成题包   3 重新评分   4 环境检查' if layer=='1' else
            '1 新批次或同名网络续跑   2 导出单题包   3 查看已存成绩   4 离线检查')
    action=input('选择操作：'+prompt+' > ').strip()
    if action not in ('1','2','3','4'):raise ValueError('操作无效')
    name=input('批次名（英文、数字、短横线、下划线）> ').strip()
    import re
    from pathlib import PureWindowsPath
    if not re.fullmatch('[a-zA-Z0-9_-]{1,60}',name) or PureWindowsPath(name).is_reserved():
        raise ValueError('批次名无效')
    if agent=='EconHarness' and name.lower()=='pilot_v6':raise ValueError('pilot_v6 已作废')
    if layer=='2':
        import modules_runner
        return modules_runner.launch(agent,name,action)
    spec=input('题号（如 1,6,20,28-30 或 all）> ').strip()
    select(spec)
    action={'1':'run','2':'prepare','3':'grade','4':'check'}[action]
    return first(agent,name,spec,action)

def maintenance():
    choice=input('3 DSH 历史补测   4 刷新统一成绩   6 旧版 DEV04 v0.3 > ').strip()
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
            print('没有待启动的补测题，已有记录不会重跑。')
            return alignment.refresh()
        print('DSH ·',alignment.BATCH,'仅运行',','.join(ids),'，每题上限 1200 秒。')
        args=dsh.preflight('DeepSeek')
        if input('确认数据授权及 API 费用，输入 RUN 开始 > ').strip()=='RUN':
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
    print(agent,name,len(ids),'题',','.join(ids),flush=True)
    args=None
    if action=='run':
        if agent=='WorkBuddy':
            import workbuddy
            args=workbuddy.preflight()
            print('同批续跑会归档并重新计费执行网络失败、中断和超时题。')
        elif agent=='DeepSeek':
            args=dsh.preflight(agent)
        else:
            econ.preflight()
            print('同批次将跳过已记录成绩，网络失败、手动中断或遗留运行中题将归档后从该题开头重跑并计费。')
            print('本机执行 Python，仅有访问审计，无系统级沙箱。工具摘要可能发往云端。')
        if input('确认数据授权及 API 费用，输入 RUN 开始 > ').strip()!='RUN':
            return
    if agent in ('DeepSeek','WorkBuddy'):
        dsh.run(agent,name,ids,action,args)
    else:
        econ.main(action,ids,name)

if __name__=='__main__':
    try:
        launch()
    except (OSError,KeyError,RuntimeError,ValueError,subprocess.TimeoutExpired,EOFError) as exc:
        print('未完成，请检查菜单选项、批次名和题号。',exc)
    except KeyboardInterrupt:
        print('已中断。')
