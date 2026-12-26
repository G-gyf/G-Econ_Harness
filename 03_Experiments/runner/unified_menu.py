"""Shared benchmark menu. Keep operation numbers stable across versions."""
import subprocess
import warnings
import launcher
import menu_ui as ui


def launch():
    warnings.filterwarnings('ignore',message='Workbook contains no default style.*',category=UserWarning,
                            module=r'openpyxl\.styles\.stylesheet')
    layer=ui.ask('测评中心',{'1':'第一层  DEV03 · 100 题','2':'第二层  Course8 · 30 题','0':'维护工具'})
    if layer=='0':return launcher.maintenance()
    if layer not in ('1','2'):raise ValueError('题库无效')
    agent=ui.MODELS.get(ui.ask('选择模型',{i:ui.label(a) for i,a in ui.MODELS.items()}))
    if not agent:raise ValueError('模型无效')
    options={'1':'新建或续跑','2':'导出题包','3':'重新评分','4':'环境检查'}
    title='DEV03'
    if layer=='2':
        import course8_resume as course
        title=course.m.VERSION
        options.update({'3':'查看成绩','4':'离线检查','5':'原批复评并归档旧分','6':'复核答卷','7':'换题后增量测评','8':'两批同题对比并导出'})
    action=ui.ask(f'{title}  ·  {ui.label(agent)}',options)
    if action not in options:raise ValueError('操作无效')
    if action=='4':
        if layer=='2':return course.m.launch(agent,'',action)
        return launcher.first(agent,'','','check')
    if layer=='2' and action in ('1','3','5','6','7','8'):
        existing=[p for p in (course.RESULTS/agent).glob('*') if not p.name.startswith('.') and (p/'batch.json').is_file()]
        recent=sorted(existing,key=lambda p:(p/'batch.json').stat().st_mtime,reverse=True)[:6]
        if recent:print('最近批次  '+'  '.join(p.name for p in recent))
    name=ui.name(input('来源批次 > ' if action=='7' else '批次名 > ').strip())
    if agent=='EconHarness' and name.lower()=='pilot_v6':raise ValueError('pilot_v6 已作废')
    if layer=='2':
        if action!='2':course.check_name(agent,name)
        if action=='1':return course.start(agent,name)
        if action=='8':
            import course8_compare
            other=ui.MODELS.get(ui.ask('对照模型',{i:ui.label(a) for i,a in ui.MODELS.items()}))
            if not other:raise ValueError('模型无效')
            return course8_compare.compare(agent,name,other,ui.name(input('对照批次 > ').strip()))
        if action=='7':
            import course8_increment
            return course8_increment.launch(agent,name,ui.name(input('新批次 > ').strip()))
        if action in ('5','6'):
            home=course.home_of(agent,name)
            batch=course.m.read(home/'batch.json')
            if action=='5':return course.versions.update(home,batch)
            import course8_review
            return course8_review.menu(home,batch)
        return course.m.launch(agent,name,action)
    spec=input('题号  1,6,20-28 或 ALL > ').strip()
    launcher.select(spec)
    return launcher.first(agent,name,spec,{'1':'run','2':'prepare','3':'grade','4':'check'}[action])


if __name__=='__main__':
    try:launch()
    except (OSError,KeyError,RuntimeError,ValueError,subprocess.TimeoutExpired,EOFError) as exc:
        print('未完成  ',exc)
    except KeyboardInterrupt:
        print('已中断')
