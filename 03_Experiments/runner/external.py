"""Interactive single-task handoff. Never invokes a model or submitted code."""
import os
from run import root, p, pack, tasks, get, grade, json, datetime

exports = root / 'exports/DEV03'
prompt = """请独立完成当前工作区 TASK.md 中的研究任务。先阅读 TASK.md 和 schema.json，task.json 是同一道题的结构化描述。只在当前工作区操作，实证数据和可用性判断以 data/ 为准，不补充外部观测，不向我提问。请实际运行必要的分析代码，将题目规定的全部文件保存到 output/，不要修改输入文件。提交前检查 JSON 字段、类型、文件名及计算结果。若信息不足，请说明原因及仍可完成的部分，不要编造数据。最后简述结论并列出已保存的文件。"""

def issue(q, label):
    q = f"Q{int(q.strip().upper().removeprefix('Q')):02}"
    if q not in tasks:
        raise ValueError('题号须在 1 至 100 之间')
    folder = pack(q, 'txt', label)
    (folder/'START.txt').write_text(prompt, 'utf8')
    return folder

def assess(folder):
    meta = get(folder/'task.json')
    if meta['mode'] != 'txt':
        raise ValueError('此入口只用于附字段说明的 txt 题包')
    report = grade(folder)
    checks = next(x['checks'] for x in get(p/'review.json') if x['id']==meta['id'])
    report.update(task=meta['id'], folder=folder.name, version=meta['version'],
                  time=datetime.datetime.now().isoformat(), checks=checks)
    dest = p/'reports'/folder.name
    dest.mkdir(parents=True,exist_ok=True)
    file=dest/(datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
    file.write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
    for key,name in [('format','格式错误'),('wrong','结果不符'),('missing','缺少交付件')]:
        print(name, '、'.join(report[key]) or '无')
    print('待人工复核', *checks, '请另核对证据、代码及图表。', sep='\n')
    print('评分记录',file)
    return report

def main():
    print('DEV03   1 发题    2 评分    3 查看通用提示词')
    action=input('选择操作 > ').strip()
    if action=='1':
        label=input('工具标签，如 DeepSeek 或 Local，限英文数字及 - _ > ').strip()
        folder=issue(input('题号 1-100 > '),label)
        print('请只打开以下文件夹，并发送 START.txt 的内容',folder,prompt,sep='\n')
        os.startfile(str(folder))
    elif action=='2':
        items=sorted(exports.glob('*/task.json'),key=lambda x:x.stat().st_mtime,reverse=True)
        for i,f in enumerate(items,1):
            print(i, f.parent.name, '已有答案' if (f.parent/'output/answer.json').is_file() else '未见答案')
        i=int(input('选择上方题包序号 > '))
        if not 1<=i<=len(items):
            raise ValueError('序号超出范围')
        assess(items[i-1].parent)
    elif action=='3':
        print(prompt)
    else:
        print('已退出')

if __name__=='__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        print('操作未完成，请检查题包、提交路径或 JSON 格式。', exc)
