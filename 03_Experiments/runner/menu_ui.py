"""Shared console layout for the benchmark launcher."""
from pathlib import PureWindowsPath
import re

MODELS = {'1':'DeepSeek','2':'WorkBuddy','3':'EconHarness'}


def label(agent):
    return 'DSH' if agent=='DeepSeek' else agent


def section(title):
    print('\n'+title)
    print('─'*48)


def ask(title, options):
    section(title)
    for key,value in options.items():
        print(f'  {key}  {value}')
    return input('选择 > ').strip()


def name(value):
    if not re.fullmatch('[a-zA-Z0-9_-]{1,60}',value) or PureWindowsPath(value).is_reserved():
        raise ValueError('批次名限 1–60 位英文、数字、短横线或下划线')
    return value


def ids(keys):
    keys=list(keys)
    if len(keys)<9 or not all(re.fullmatch('[TQ][0-9]+',k) for k in keys):
        return '、'.join(keys) or '无'
    groups=[]
    for k in keys:
        if groups and k[0]==groups[-1][-1][0] and int(k[1:])==int(groups[-1][-1][1:])+1:
            groups[-1].append(k)
        else:groups.append([k])
    return '、'.join(g[0]+'–'+g[-1] if len(g)>2 else '、'.join(g) for g in groups)


def number(v):
    return '—' if v is None else f'{v:.2f}'


def tasks(table):
    for k,row in table.items():
        print(f'  {k}  {row[0]}')


def run_prompt():
    return input('确认数据授权与费用，输入 RUN 启动，回车取消 > ').strip()=='RUN'
