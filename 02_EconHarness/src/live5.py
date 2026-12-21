from core import *
from model import DeepSeek
from delivery import standard_outputs
import math,uuid
cases=[
('识别包含营业收入 revenue 的 CSV。返回 file 文件名含扩展名，columns 按原顺序列出该文件所有字段。先调用 profile 检查字段。',{'a.csv':'id,year,assets\n1,2024,20','b.csv':'firm,year,revenue\nA,2024,35'},dict(file='b.csv',columns=['firm','year','revenue'])),
('对 x 排除缺失后计算 n、mean、median、sd（样本标准差）。',{'stats.csv':'x\n1\n3\nNA\n5\n7'},dict(n=4,mean=4.0,median=4.0,sd=math.sqrt(20/3))),
('先用 execute_plan 批量检查两表字段，再按 id 和 year 内连接，返回匹配行数 n 和每行 debt/assets 的等权均值 mean。',{'left.csv':'id,year,assets\nA,2023,100\nA,2024,200\nB,2024,80\nC,2024,60','right.csv':'id,year,debt\nA,2024,20\nB,2024,40\nA,2022,15'},dict(n=2,mean=.3)),
('先删除完全重复行，再将 amount 无法解析为数值或为负的行排除。返回删除重复行数 duplicates、其后排除行数 invalid、有效行数 n、有效金额合计 total。',{'raw.csv':'id,amount\nA,10\nA,10\nB,bad\nC,-4\nD,0\nE,25.5'},dict(duplicates=1,invalid=2,n=3,total=35.5)),
('按公司计算相邻自然年度销售增长率 sales_t/sales_前一年-1。跳过跨年缺口及前值为零。返回有效配对数 n、平均增长率 mean、参与配对的当年年份 years 升序去重整数列表。依据说明排除原因。',{'panel.csv':'id,year,sales\nA,2024,150\nB,2022,0\nC,2024,80\nA,2023,100\nB,2023,10\nC,2023,100\nA,2021,50\nD,2022,40\nD,2023,50'},dict(n=3,mean=.55/3,years=[2023,2024]))]
def match(a,b):
    if isinstance(b,dict):
        return isinstance(a,dict) and a.keys()==b.keys() and all(match(a[k],v) for k,v in b.items())
    if isinstance(b,float):
        return type(a) in (int,float) and math.isclose(a,b,abs_tol=1e-9,rel_tol=1e-6)
    if isinstance(b,list): return type(a)==list and len(a)==len(b) and all(match(x,y) for x,y in zip(a,b))
    return type(a)==type(b) and a==b
class Limited(DeepSeek):
    def __call__(self,ctx,remaining):
        if len(self.usage)>=8:
            return dict(action='report_blocker',reason='integration cap')
        return super().__call__(ctx,remaining)
def main():
    base=Path(__file__).resolve().parent/'runs'/('live5-'+uuid.uuid4().hex[:8])
    print(base.name,flush=True)
    rows=[]
    for i,(task,files,gold) in enumerate(cases,1):
        src=base/f'S{i}'
        (src/'data').mkdir(parents=True)
        for name,data in files.items():
            (src/'data'/name).write_text(data+'\n','utf8')
        (src/'TASK.md').write_text(task+' 仅用本题数据。答案仅含指定键，数值用JSON数字。提交UTF8答案、依据和可复算代码。','utf8')
        save(src/'task.json',{'submission':{'outputs':standard_outputs()}})
        agent=Limited()
        agent.actions=True
        row=dict(task=i,expected=gold)
        try:
            root=start(src,base/f'run{i}',agent,required_keys=list(gold))
            state=read(root/'state.json')
            out=root/'output'
            answer=read(out/'answer.json') if (out/'answer.json').exists() else None
            row.update(status=state['status'],answer=answer,passed=state['status']=='checked' and match(answer,gold),seconds=state['elapsed'],run=root.name)
        except Exception as exc:
            row.update(status=type(exc).__name__,http=getattr(exc,'status_code',None),error_code=getattr(exc,'code',None))
        row.update(calls=len(agent.usage),tokens=sum((u or {}).get('total_tokens',0) for u in agent.usage))
        rows.append(row)
        save(base/'report.json',rows)
        print(row,flush=True)
        if row.get('http') in (401,402,403) or row['status']=='APIConnectionError':
            break
if __name__=='__main__':
    main()

