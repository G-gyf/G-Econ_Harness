"""Unified operator entry. No model calls until explicit RUN."""
import subprocess
import headless as dsh
import econ
from batch import select

def launch():
    print('DEV03 · 1 DeepSeek Harness (DSH)    2 EconHarness')
    print('        3 DSH 新题面补测（6 题）    4 刷新统一成绩（离线）')
    choice=input('选择 > ').strip()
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
    agent={'1':'DeepSeek','2':'EconHarness'}[choice]
    action={'1':'check','2':'prepare','3':'run','4':'grade'}[input(
        '1 环境检查   2 生成题包   3 运行或续跑   4 重新评分 > ').strip()]
    if action=='check':
        if agent=='DeepSeek':
            dsh.preflight(agent)
        else:
            econ.preflight()
        return
    name=input('批次名（英文、数字、短横线、下划线）> ').strip()
    if not name:
        raise ValueError('批次名不能为空')
    from run import PROJECT, root
    import re
    if not re.fullmatch('[a-zA-Z0-9_-]+', name):
        raise ValueError('批次名格式错误')
    if agent=='EconHarness' and name.lower()=='pilot_v6':
        raise ValueError('pilot_v6 已作废，只供追溯。')
    archive=PROJECT/'05_Archive/Experiments'/agent/(name+'.zip')
    if archive.exists() and not (root/'exports/Compact'/agent/name).is_dir():
        raise ValueError(f'已归档，请换新批次或先恢复原题包。恢复命令为 python -B 05_Archive/Experiments/restore.py {agent} {name}')
    ids=select(input('题号（如 1,6,20,28-30 或 all）> ').strip())
    print(agent,name,len(ids),'题',','.join(ids),flush=True)
    args=None
    if action=='run':
        if agent=='DeepSeek':
            args=dsh.preflight(agent)
        else:
            econ.preflight()
            print('同批次将跳过已记录成绩，网络失败、手动中断或遗留运行中题将归档后从该题开头重跑并计费。')
            print('本机执行 Python，仅有访问审计，无系统级沙箱。工具摘要可能发往云端。')
        if input('确认数据授权及 API 费用，输入 RUN 开始 > ').strip()!='RUN':
            return
    if agent=='DeepSeek':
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
