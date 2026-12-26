"""课程模块公开任务。仅输出单题题面和必需的字段契约。"""
tasks={
'T01':('OLS 与基础实证研究','沿用 A01',[],[],[],'pooled_ols'),
'T02':('面板数据与固定效应','研究 2016—2025 年企业上一年资产负债率与当年 ROA 的关系，控制上一年企业规模，使用企业和年份双向固定效应。保留全部有效公司年，报告杠杆与规模系数、包含两组固定效应的整体普通 R²、仅出现一期的企业数及企业总数。', ['firm_id','year'],['roa','lev','size'],['beta','size_beta','r2','singletons','firms'],'twfe'),
'T03':('内生性与工具变量','使用 2017—2025 年公司年，解释当年 ROA。将上年资产负债率视为内生变量，控制上年规模，以前两年中的较早一年（t−2）的资产负债率为唯一排除工具，做含截距的混合 2SLS。报告第一阶段工具系数、排除工具的常规同方差 F、同样本 OLS 和 2SLS 杠杆系数。判断仅凭数据与一阶段强度是否足以确认排除限制。',['firm_id','year'],['roa','lev','size','instrument'],['first','first_f','ols','iv','exclusion_proven'],'2sls'),
'T04':('DID 与政策评估','用真实财报做假设政策演练。假设一项纾困政策于 2020 年初覆盖 2018 年末资产负债率不低于 50% 的企业。仅使用 2018 年能确定分组、2019 和 2020 年均可观察 ROA 的企业。做无其他控制的两组两期 DID。报告两组企业数、各组平均前后变化和处理组相对变化。判断题给资料本身能否证明平行趋势。不得将结果描述为真实政策效果。',['firm_id','year'],['roa','treated','post'],['treated_n','control_n','treated_change','control_change','did','parallel_proven'],'did'),
'T05':('PSM 与合成控制','比较 2022 年末资产负债率不低于 50% 的企业与其他企业的 2023 年 ROA。仅取 2021 年 ROA 与规模、2022 年分组、2023 年结果均有效的企业。以这两项 2021 年特征做含截距无惩罚 Logit 倾向得分。按概率绝对距离一对一有放回最近邻，不裁剪、无卡尺，并列取数值 ID 最小者。提交每家企业的概率 p，处理企业另填匹配企业 match_id，对照留空。报告处理数、不同被用对照数、匹配后平均对照 ROA、处理组平均匹配差及平均匹配距离。',['firm_id'],['pre_roa','size','treated','roa','p','match_id'],['treated_n','unique_controls','counterfactual','att','mean_distance'],'psm'),
'T06':('Logit、Probit、Tobit','使用 2016—2025 年数据，以当年净利润严格为负为亏损，以上年资产负债率和上年规模解释亏损概率。估计含截距、不含固定效应的无惩罚混合 Logit。报告亏损数、截距、两项斜率、样本内平均预测概率及杠杆率的平均边际效应（连续导数）。提交逐行预测概率 p。',['firm_id','year'],['loss','lev','size','p'],['loss_n','intercept','beta','size_beta','mean_p','ame'],'logit'),
'T07':('资产定价与事件研究','按 Fama–MacBeth 逐期横截面方法，考察 2021—2025 年个股上月含红利再投资收益率对当月同口径收益率的线性关系。按证券代码配对相邻自然月，每月等权含截距 OLS。逐月交有效证券数、截距与斜率。报告有效月份、合计证券月、月斜率等权均值、基于斜率样本标准差且不做自相关调整的均值标准误和 t 值。',['month'],['n','alpha','slope'],['months','pairs','premium','se','t'],'fmb'),
'T08':('GMM 与时间序列','按各月有效证券等权构造含现金红利再投资的月收益指数回报。用 2015 年 1 月起的月回报，以含截距 OLS 估计 AR(1)，逐月扩窗重估，预测 2023 年 1 月至 2025 年 12 月。提交每期可用训练回归对数、截距、斜率、预测与实际月回报。报告预测期数、首末预测、RMSE 和 MAE。只评历史统计预测。',['month'],['train_n','alpha','phi','forecast','actual'],['months','first','last','rmse','mae'],'ar1')}
def question(k):
    title,body,keys,cols,fields,model=tasks[k]
    if k=='T01':
        from pathlib import Path
        return (Path(__file__).resolve().parent.parent/'A01/public/TASK.md').read_text(encoding='utf8').replace('A01','T01').replace('run.py','analysis.py')
    return (f'# {k}　{title}\n\n{body}\n\n'
            f'交 evidence.csv，列为 {", ".join(keys+cols)}。'
            f'模型代码 {model}。results[0] 按题意顺序使用 {", ".join(fields)}。'
            '其余要求见通用交付协议。')
