"""Public single-task view. The evaluator retains scoring tolerances and checks."""
import json, shutil, hashlib, tempfile
from pathlib import Path
from run import tasks,files,check_inputs,digest,get

DECISIONS = {
1:'挑选能区分各表的证据，说明识别依据。',
2:'如果只能开展部分分析，你会保留哪些指标？',
3:'说明现有数据能达到的最高时间精度和可交付结果。',
5:'说明当前证据能支持的研究范围。',
6:'判断哪些指标可以可靠交付，列明证据或缺口。',
7:'说明如何排除不适合该定义的候选科目。',
8:'说明所选匹配键适用于哪些记录。',
12:'比较各口径的时间窗口和适用情形。',
13:'自行确定年限计量规则，说明异常日期如何处理。',
14:'选择易于论文引用的符号与代码名，并说明下标。',
15:'写出公式，解释断年时如何处理。',
16:'说明三个统计对象的区别和各自分母。',
18:'结合一种具体研究用途解释主口径与备选口径的取舍。',
21:'基于字段含义，说明你会如何处理空白及可能的影响。',
23:'判断适合保留哪些证券，说明样本代表性如何变化。',
24:'对标记的极端值提出处理建议并说明需要补查的证据。',
29:'若目标是描述各年全体企业，你是否会沿用这一筛选规则？',
40:'如果要描述典型企业，你会优先报告哪个结果？为什么？',
42:'评估这一统计结果能支持的结论范围。',
45:'判断各年覆盖差异如何影响样本使用。',
46:'选择适合同时呈现位置与离散程度的图形。',
47:'选择能同时表现比例和样本规模的图形。',
48:'说明图中哪些特征值得进一步检查。',
49:'解释图中的缺口能否直接视为未披露。',
50:'选择适合比较两组趋势的图形，并解释结果差异。',
52:'说明哪些比较有数据支持，哪些还需事件资料。',
53:'说明你如何区分公司和证券，论证所选主键。',
65:'自拟论文符号，说明单位、来源和时间下标。',
66:'评估现有证据能否区分不同缺失机制。',
74:'给出与你观察到的分布相符的处理建议和局限。',
82:'说明判断交易状态还需哪些证据。',
87:'说明负值对样本构成和经济解释的影响。',
94:'根据图形判断跨年比较是否可靠。',
97:'自拟一个后续研究用途，选择样本并解释取舍。',
100:'提交可追溯的变量字典与筛选日志，解释缺失情况、样本选择和复算步骤。'}

DELIVERY={
1:'basic、balance、income、cash 依次填年度基本信息、资产负债表、利润表、直接法现金流量表的完整文件名。每表仅举 1—2 个有辨识力的字段，列出原名、含义和辨识理由，无需完整字段清单。',
6:'margin、cash 分别判断净利润率、经营活动现金流量净额能否直接取得或推算。cash_field 填现金流来源列名。',
7:'file 为文件名，numerator、denominator 为分子和分母列名，keys 为两个键列名的集合。说明流动负债能否替代。',
8:'income、basic 各只填两个匹配键的原始列名，第一项为证券代码，第二项为日期。',
13:'established、listed 为相应日期列名，age_symbol、listing_symbol 为论文符号。说明下标含义。',
14:'field 为字段原名，unit 为原始金额单位的中文名称，code_name 为英文代码名，symbol 为论文符号。说明观测单位。',
15:'current、lag、growth 为相应论文符号，lag_years 为滞后自然年数。',
18:'primary、alternative 分别填两个不同的 ROA 字段代码，symbol 填主口径符号。列出公式、适用条件和局限。',
21:'field 为字段原名，blank、zero、nonzero 为三类互斥记录数。说明填零是否可取。',
23:'以期内出现过的证券为母体。firms 为证券数，pairs 为不同证券年度数，complete_codes 为完整覆盖证券代码，gaps 为全部证券在11年内缺少的证券年度总数。讨论缺口原因。',
24:'为便于横向比较，统一报全期 1.5 倍四分位距规则下的 below、above，即严格低于下界和高于上界的记录数。',
29:'firms 和 rows 为固定样本的证券数与证券年度数。说明与逐年匹配的区别。',
40:'pooled 为证券年度等权资产均值，firm_mean 为各证券时间均值的等权平均。',
42:'r 为 Pearson 相关系数，count 为有效配对数。',
52:'events 表示能否还原事件明细，pairs 为两种月回报均有效的记录数。',
53:'id 为公司标识列名，firms 为公司数，duplicate 为对应多条记录的公司年度键数。',
65:'assets、ret 分别填期末总资产、含现金红利再投资月回报的字段名。',
66:'rates 按年升序给出各年缺失比例。',
74:'统一比较基准为各年总资产中位数，等于中位数归入低组。small、large 分别为两组跨年汇总缺失率。',
82:'short 为交易天数非空且不足10天的月数，zero 为明确零成交股数的月数。',
87:'count 为净利润负且资产为正的记录数，mean 为该组净利润与期末资产之比的均值。',
97:'以公司ID区分主体。all_rows 为全部公司年度数，balanced 为完整覆盖11年的公司年度数。'}

def public_schema(x):
    if isinstance(x,dict):
        return {k:public_schema(v) for k,v in x.items() if not k.startswith('x-')}
    return x

def public(k):
    t=tasks[k];i=int(k[1:])
    scope=t['scope']
    rules=list(dict.fromkeys(t['rules']))
    if any('不提前舍入' in x for x in rules):
        rules=[x for x in rules if x not in ('金额以元计。','比率或收益率用小数表示。')]
        if '金额以元计。' in t['rules']:rules.insert(0,'金额以元计。')
    return dict(id=k,instruction=t['instruction'],research=dict(question=t['question'],scope=scope,
                **({'decision':DECISIONS[i]} if i in DECISIONS else {})),
                submission=dict(requirements=t['deliver'] if i in (66,74) else DELIVERY.get(i,t['deliver']),rules=rules,
                    outputs=t['outputs'],schema=public_schema(t['schema'])))

def render(k):
    x=public(k);r=x['research'];s=x['submission'];t=tasks[k]
    blocks=['# '+k,x['instruction'],'## 研究需求',r['question'],r['scope'],r.get('decision'),
            '## 交付协议',s['requirements'],''.join(s['rules']),
            '仅将这些顶层字段写入 output/answer.json（UTF-8）　'+t['fields'],
            '用 output/evidence.md 说明结论、证据、所用字段和必要假设。引用外部方法时注明来源。']
    if t['code']:blocks.append('可复算代码任选一种提交　'+'、'.join(t['outputs']['analysis']))
    return '\n\n'.join(b for b in blocks if b)+'\n'

def version():
    h=hashlib.sha256()
    for k in tasks:
        h.update(render(k).encode())
        h.update(json.dumps(public(k),sort_keys=True).encode())
    return h.hexdigest()

def pack_one(k,d):
    paths=list(files(tasks[k],'txt'));check_inputs(paths)
    d.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=d.parent) as tmp:
        stage=Path(tmp)/k
        (stage/'data').mkdir(parents=True);(stage/'output').mkdir()
        for f in paths:shutil.copyfile(f,stage/'data'/f.name)
        (stage/'TASK.md').write_text(render(k),'utf8')
        (stage/'task.json').write_text(json.dumps(public(k),ensure_ascii=False,indent=2),'utf8')
        stage.rename(d)

def check(k,d):
    if get(d/'task.json')!=public(k) or (d/'TASK.md').read_text('utf8')!=render(k):
        raise ValueError('题面或协议发生变化')
    src=list(files(tasks[k],'txt'));check_inputs(src)
    if {f.name for f in (d/'data').iterdir()}!={f.name for f in src} or any(digest(f)!=digest(d/'data'/f.name) for f in src):
        raise ValueError('题包数据与冻结版不一致')
