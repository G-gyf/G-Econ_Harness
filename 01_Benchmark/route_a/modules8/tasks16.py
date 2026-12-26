"""Public tasks. Field order is part of the delivery contract."""
Y=[2018,2019,2020,2022,2023,2024,2025]
def make(title,text,cols,results,method,key='firm_id year'):
    return title,text,key.split(),cols.split(),results.split(),method
NEW={
'T09':make('现金持有与销售增长的曲线关系',
'以 2016–2025 年营业收入同比增长率为结果，做含截距混合 OLS，解释变量为上年现金比及其平方，控制上年规模。交增长率、上年现金比、上年规模和实际平方项。报告现金比一次、二次项系数、拐点、实际现金比最小及最大值、两端边际效应和拐点是否严格位于样本范围内。结合观测范围解释能否支持样本内转折。',
'growth cash size square','linear quadratic turn minimum maximum slope_min slope_max inside','quadratic_ols'),
'T10':make('经营现金流与现金持有的一阶差分',
'对 2016–2025 年现金比、经营现金流率与规模分别取本年相对上一自然年的变化，按此顺序交明细。以第一项为结果、后两项为解释变量，在差分方程中含截距和年份效应，按企业聚类 CR1。报告观测数、企业数、研究期当年末已上市且当年身份及变量有效、但缺有效上年而损失的行数，两项斜率及同序标准误。损失量以差分前当年样本为分母，允许上年未上市。',
'dcash dflow dsize','n firms lost flow_beta size_beta flow_se size_se','fd_year_cr1'),
'T11':make('现金持有的两阶段估计与推断',
'2017–2025 年，营业收入同比增长率为结果，上年现金比视为内生，控制上年规模，t−2 现金比作唯一排除工具。两阶段均含截距，使用普通同方差推断，残差自由度均按样本量减结构参数个数。交增长率、内生项、控制项、工具、一阶段现金比拟合值和结构残差。报告第一阶段工具斜率、2SLS 现金比斜率、直接把第二阶段当 OLS 的标准误、正确的 2SLS 标准误、该设定是否足以证明排除限制、正确标准误减前一标准误的有符号差。保留双精度，解释两类残差。',
'growth cash size iv fitted resid','first beta naive_se iv_se exclusion_proven se_gap','iv_compare'),
'T12':make('模拟干预的动态效应',
'2018–2025 每年年末均已上市且身份、所需变量完整，2018 年末资产负债率至少 50% 的企业为处理组。2022 年初模拟干预，估计现金比动态 DID。纳入企业和年份固定效应，2021 为基期，处理组指示分别与其他年度交互。交现金比与固定组别。报告处理、对照企业数，按年份升序分别列各交互系数和企业聚类 CR1 标准误，三项提前期共同为零的 Wald 卡方统计量与右尾概率、能否据此证明平行趋势，最后逐年列双侧正态 95% 区间下限和上限。说明假设政策的解释边界。',
'cash treated','treated_n control_n '+' '.join([f'b{j}' for j in Y]+[f'se{j}' for j in Y]+['wald','pvalue','parallel_proven']+[f'{side}{j}' for j in Y for side in ('lo','hi')]),'dynamic_did'),
'T13':make('共同支撑、复用权重与匹配平衡性',
'2021–2023 年各年末均已上市且身份和变量有效。2022 年末资产负债率至少 50% 为处理，结果为 2023 年营业收入同比增长率。以 2021 年规模、现金比、经营现金流率做含截距无惩罚 Logit。两组原倾向概率范围的闭区间交集为共同支撑，不重新估计。区内按绝对概率距离一对一有放回最近邻，无卡尺，并列取数值企业 ID 最小者。按企业交全体估计样本，列为三项特征、组别、结果、概率、保留指示、保留处理者的匹配对象（其余留空）、每个企业被用作对照的次数。报告支撑下上界、保留处理数、两组合计剔除数、不同被用对照数、保留处理者平均匹配差、匹配前后三项特征的有符号标准化均值差（先前三项再后三项）。处理减对照，分母固定为裁剪前两组样本方差均值的平方根，后期按匹配次数重复计入。说明目标人群变化。',
'size cash flow treated growth p keep match_id uses','low high kept_treated dropped controls att before_size before_cash before_flow after_size after_cash after_flow','support_psm','firm_id'),
'T14':make('负经营现金流的 Probit 边际效应',
'2016–2025 年经营活动现金流量净额严格为负记 1。以上年现金比、上年规模、上年净利润严格为负的指示做含截距无惩罚混合 Probit。交上年现金比、规模、当年负现金流指示、上年亏损指示、预测概率、现金比逐行边际效应及亏损从 0 变 1 的逐行概率变化（其他特征保持原值）。报告负现金流观测数、截距、上述三项斜率、平均预测概率和后两列均值。限事后分析。',
'cash size negative loss p me change','events intercept cash_beta size_beta loss_beta mean_p ame discrete','probit_effects'),
'T15':make('市值形成期与组合持有收益',
'持有月份 2016-01 至 2025-12。按上一自然月末有效正流通市值升序，市值相同按六位证券代码升序，等数量分为三组，余数从小组起每组多一只。形成时不得预看持有月。固定组别后剔除持有月含红利收益缺失者，在组内重新归一化。交实际持有证券月的上月流通市值（数据库千元）、组号 1 至 3、当月收益、形成市值权重、当月等权及市值加权的小减大收益（同月重复）。报告持有月数、有效证券月数、两种月差各自时间均值、首月等权差、末月市值加权差。stock 为六位证券代码。',
'cap bucket ret weight ew vw','months pairs mean_ew mean_vw first_ew last_vw','size_sort','stock month'),
'T16':make('滚动选阶与样本外单步预测',
'按每月有效证券等权构造含红利收益序列。2023-01 至 2025-12 逐月单步预测，每次仅用此前 60 个自然月。在含截距 AR(1)、AR(2)、AR(3) 中按 BIC 最小选阶，并列取低阶。三者采用共同的 57 个响应观测做 OLS，预测直接用各自该次估计。BIC 采用高斯残差方差的极大似然估计、自然对数、剔除高斯常数项，惩罚参数只计截距与斜率，不除以样本量。交三项 BIC、选阶、选中预测、同窗 AR(1) 预测及实际收益。报告预测期数、各阶被选次数、选阶与固定一阶的 RMSE 和末期选阶预测。',
'bic1 bic2 bic3 order forecast ar1 actual','months n1 n2 n3 rmse rmse1 last','rolling_bic','month')}
def supplement(k):
    if k not in NEW:return ''
    s='\n本题 samples[0].n 为 evidence.csv 数据行数。结果按字段顺序对应，判断填 JSON 布尔，计数填整数。说明写入 evidence.md。'
    if k<'T15':
        s+=' 年末合并报表，现金比指货币资金占期末资产比例，经营现金流率指经营活动现金流量净额占当期期末资产比例，规模取元计资产的自然对数。普通面板先使用身份有效的完整历史，再要求结果当年末已上市。政策和匹配题按题面各期资格。连续变量如作极值处理，针对最终估计样本（匹配题为支撑筛选前）的分析列，先形成增长、差分和原始组别，再处理连续输入与连续结果，最后生成平方、拟合、残差和效应等派生量。'
    if k in ('T10','T12'):s+=' CR1 同时采用簇数修正及残差自由度修正，后者分子为观测数减一，分母按包含全部固定效应的设计矩阵秩计算。'
    return s


from tasks import tasks as original,question as original_question
tasks={**original,**NEW}
def question(k):
    if k not in NEW:return original_question(k)
    title,text,keys,cols,fields,model=NEW[k]
    return f"# {k}　{title}\n\n{text}\n\nevidence.csv 列为 {', '.join(keys+cols)}。模型代码 {model}。results[0] 字段为 {', '.join(fields)}。"+supplement(k)
