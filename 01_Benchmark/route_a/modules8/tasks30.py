"""Public Course8 tasks, keyed by development batch, with explicit output contracts."""
from tasks16 import tasks as earlier, question as previous, make

MARKET={23,24,30}
WINDOWS=[(g,t) for g in (2021,2023) for t in range(g,2026)]
SCM=('2016–2025 各年末均已上市、身份和现金比完整。预先指定证券 000027 为 2022 年初起受模拟干预企业。'
     '供体取同样合格的其余企业，拟合 2016–2021 现金比路径，等权逐年误差平方和加 0.001 倍供体权重平方和，权重非负且和为一。不得用干预后结果拟合。若整体缩尾，界限仅取全体前期企业年并沿用到后期；分年法各年单独处理。')
NEW={}
def define(n,title,text,columns,results,model,key='firm_id year'):
    NEW[f'T{n}']=make(title,text,columns,results,model,key)

define(17,'负经营现金流与杠杆斜率',
'2016–2025 营业收入同比增长率对上年杠杆、上年经营活动现金流量净额严格为负的指示、二者交互和上年规模做含截距混合 OLS。交结果、杠杆、分组、交互和规模。报告非负组和负组杠杆斜率、负组减非负组差值、差值的企业聚类 CR1 标准误、检验差值为零的带符号 t 和双侧 p（企业数减一自由度）。解释组间差异。',
'growth lev negative interaction size','nonnegative negative_slope difference se t p','interaction_ols')
define(18,'固定效应吸收与分组斜率',
'以 2017 年末已上市且固定资产比有效企业为基准，中位数及以上固定为高组。2018–2025 年用上年经营现金流率、高组指示及其交互解释现金比，含企业和年份固定效应。交现金比、上年流率、组别和交互。报告原始中位数、高组主效应是否被吸收、交互系数、低组与高组斜率、剔除两类固定效应后的组内 R²。解释可识别性。',
'cash rate high interaction','median absorbed interaction low high within_r2','twfe_interaction')
define(19,'多工具与过度识别',
'2018–2025 年营业收入同比增长率对上年现金比做含截距 2SLS，控制上年规模，排除工具为前二年和前三年现金比。普通同方差设定。交结果、内生项、控制、两个工具、一阶段拟合值和结构残差。报告排除工具联合一阶段 F、部分 R²、现金比系数、Sargan 统计量（含截距辅助回归）、自由度、卡方右尾概率，以及不拒绝能否证明工具全部有效。',
'growth cash size z2 z3 fitted resid','joint_f partial_r2 beta sargan df p proven','overid_iv')
define(20,'分批处理与对照资格',
'2018–2025 各年末均上市且身份、现金比及所需基准变量完整。按 2018 年原始固定资产比升序、并列按企业 ID 数值升序，等数三组，余数从第一组起各多一家。依次于 2021、2023 年初模拟处理、从未处理。以现金比为结果，估计每批各处理后年份的无协变量组期 ATT，基期为该批处理前一年，对照为该结果年尚未处理者（含从未处理）。交现金比、首次年份（从未填 0）、当年可作对照指示。按批次再按年份升序报告八个 ATT 及按处理企业年加权的总效应，再报 2021 年和 2023 年的合格对照企业数、两批处理后企业年总数及第一批占处理后企业年的比例。解释对照构成。',
'cash cohort control',' '.join(f'att_{g}_{t}' for g,t in WINDOWS)+' pooled controls21 controls23 treated_years share21','group_time_att')
define(21,'合成控制的干预前拟合',SCM+
'按全体企业年交现金比、是否原处理企业、各企业供体权重（对象填 0）、同年合成现金比与对象减合成的差（后二列同年重复）。报告供体数、权重和、最低供体权重、前期 RMSPE、后期平均差、2022 与 2025 年合成值。解释拟合与干预解释的边界。',
'cash treated weight synthetic gap','donors weight_sum minimum pre_rmspe mean_gap synth22 synth25','synthetic_control')
define(22,'零下限下的经营现金流率',
'2016–2025 年发布方将负经营现金流率记为零。估计含截距同方差正态左删失 Tobit，用上年规模和杠杆解释记录值。零值保留，若处理极值，记录值只在严格正子样本内处理，上年解释变量仍按全部估计样本处理。交记录值、两解释变量、删失指示、条件潜在均值、条件观测均值及观测均值对杠杆的边际效应。报告删失数、截距、规模和杠杆系数、误差标准差、两种均值的样本平均及潜在和观测两种平均杠杆边际效应。讨论删除零值的影响。',
'recorded size lev censored latent observed marginal','zeros intercept size_beta lev_beta sigma mean_latent mean_observed latent_me observed_me','left_tobit')
define(23,'滚动暴露与风险价格',
'2021-01 至 2025-12，以各月全部有含红利收益的样本证券等权收益为基准（含自身）。对当月有收益且此前连续 24 个自然月窗口至少有 18 对有效收益的证券，以该窗口含截距 OLS 估计个股对基准的暴露。逐月用暴露解释当月个股含红利收益，等权含截距 OLS。按入选证券月交窗口首末月、有效对数、暴露、当月个股收益、当月截距和斜率。报告月份数、证券月数、首末月斜率、月斜率均值、其 Bartlett 核滞后 3 期 HAC 标准误（无小样本修正）及零均值 t。说明基准的覆盖限制。',
'start end pairs beta ret alpha slope','months observations first last premium hac_se t','rolling_fmb','stock month')
define(24,'等权月收益的两步 GMM',
'2015–2025 年各月全样本有效含红利收益等权平均，估计含截距 AR(1)。工具依次为常数、前一和前二自然月等权收益。初估单位权重，二步用初估未中心化逐期矩二阶样本矩阵（除以有效期数，不加滞后）的逆。交当月、前一和前二月收益、初估三个逐期残差矩、二步残差。报告初估截距与斜率、二步权重上三角按行六项、二步截距与斜率、Hansen J、自由度及卡方右尾概率。说明正交条件、序列相关假设和检验边界。',
'ret lag1 lag2 g0 g1 g2 resid','a1 b1 w00 w01 w02 w11 w12 w22 a2 b2 j df p','two_step_gmm','month')

define(25,'控制变量与换样本',
'2017–2025 年用上年经营现金流率解释当年现金比，控制上年规模，扩展控制为截至上年末连续三个自然年度营业收入同比增长率的样本标准差。混合 OLS 均含截距。分别估计基础全样本、基础在扩展共同样本、扩展在共同样本。若作极值处理，前三个基础变量固定按基础全样本处理，波动按共同样本处理。按基础全集交现金比、上年流率、上年规模、共同样本指示、波动（不适用留空）。报告三次样本量、三次流率系数、换样本变化、加控制变化及总变化（均后减前）。解释两类变化。',
'cash rate size common volatility','n1 n2 n3 b1 b2 b3 sample_change control_change total_change','common_sample')
define(26,'同一斜率的聚类推断',
'2016–2025 营业收入同比增长率对上年固定资产比及上年规模做企业和年份双向固定效应回归。交结果、两解释变量与残差。报告固定资产比系数、企业和年份簇数，依次报告 HC1、企业 CR1、企业与年份双向聚类（各分量包括交集各自 CR1）的标准误与双侧正态 95% 区间下上限，每种顺序为标准误、下限、上限。另报固定资产比系数方差中按年份单独聚类的 CR1 分量、企业年交集 CR1 分量（均为扣除前的正值）和双向方差相对企业单向方差的有符号增量。讨论年份簇数限制。',
'growth fixed size resid','beta firms years hc_se hc_lo hc_hi firm_se firm_lo firm_hi two_se two_lo two_hi var_year var_joint increment','twfe_cov')
define(27,'候选工具与弱识别',
'2018–2025 年经营现金流率对上年杠杆做含截距 2SLS，控制上年规模。分别单独用前二年杠杆、前二年营业收入同比增长率为工具，严格使用共同样本。交结果、内生项、控制、两个工具和各自一阶段拟合值。按工具顺序各报一阶段工具系数与 F、简化式工具系数、2SLS 杠杆系数、杠杆系数为 0.1 的 Anderson–Rubin F 和右尾概率。均同方差，F 用非受限回归残差自由度。说明为何相关性不能证明外生性。',
'rate lev size zlev zgrowth fit_lev fit_growth',' '.join(f'{v}_{j}' for j in ('lev','growth') for v in ('first','f','reduced','beta','ar','p')),'compare_iv')
define(28,'时间安慰剂与污染',
'2018–2025 年各年末均已上市且身份、现金比和分组有效者，2018 年末杠杆至少 50% 为处理组。模拟政策 2022 年初开始。假设伪政策于 2020 年初实施，分别在 2018–2021、2018–2025 用组内企业年等权的两组两阶段现金比均值差估计 DID。极值处理基于完整资格面板。交现金比、处理组、伪政策后、干净窗口、实际受处理的污染行指示。报告两个 DID、后减前、长窗中实际受处理行数、长窗中进入真实政策期的全部行数及长窗能否作为干净安慰剂。解释依据。',
'cash treated post clean contaminated','short long difference exposed post_rows valid','placebo_time')
define(29,'合成控制空间安慰剂',SCM+
'对每家供体轮流实施同年伪干预，供体池剔除自身和原处理对象。前期 RMSPE 大于 1e-10 且不超过原对象两倍者有效。比值为后期 RMSPE 相对前期，分母过小留空。有效集合含原对象，比值四舍五入至八位比较。名次为严格更大数加一，尾部含并列。按企业年交现金比、各自合成路径、前后 RMSPE、比值、有效标志、供体池大小、赋给原对象的权重。报告原对象前后 RMSPE、比值、有效数、名次、尾部数及比例。解释门槛与小样本限制。',
'cash synthetic pre post ratio eligible pool original_weight','original_pre original_post original_ratio count rank tail share','placebo_space')
define(30,'非交易日公告的日频事件研究',
'2023-10-01 模拟共同公告，沪深 300 指数回报为市场收益，零日取公告后第一个指数交易日。用指数交易日历，个股采用含红利日收益，无正成交股数或收益缺失视为无效。用 [−120,−21] 窗口至少 80 对有效观测估计含截距市场模型，要求 [−3,+3] 全部有效。按入选证券和相对交易日交日期、估计窗口有效配对数、截距、市场斜率、个股收益、指数收益、异常收益、[−1,+1] 与 [−3,+3] 两个累计异常收益（证券内重复）。报告零日（仅结果字段 zero 使用 YYYYMMDD 整数，明细 date 仍用 YYYY-MM-DD）、入选证券数、两窗等权平均累计异常收益、零日平均异常收益、两窗累计异常收益严格为正的证券数。解释共同冲击下的相关性。',
'date pairs alpha beta ret market ar car1 car3','zero stocks mean_car1 mean_car3 mean_ar0 positive1 positive3','market_event','stock offset')

tasks={**earlier,**NEW}
def question(k):
    if k not in NEW:return previous(k)
    n=int(k[1:])
    title,text,keys,cols,fields,model=NEW[k]
    info='按主键 '+', '.join(keys)+' 每键一行。明细列依题意顺序，指示填 0/1，日期 YYYY-MM-DD，月份 YYYY-MM，证券代码六位。结果判断为布尔值，计数为整数。说明写入 evidence.md。'
    if n not in MARKET:
        info+=' 年末合并表，现金比、杠杆、经营现金流率和固定资产比分别为货币资金、负债合计、经营活动现金流量净额和固定资产净额占当期期末总资产的比例。规模为元计总资产自然对数。分组按原值。如处理极值，作用于最终样本的连续输入和结果，先构造增长率与波动，再处理，最后生成交互、拟合与效应。'
        if n not in (20,21,28,29):info+=' 先用身份有效的完整历史，再要求分析当年末已上市。'
    if n in (17,22,27,28):info+=' 若同时登记自行计算和现成杠杆指标，请以 answer.json 顶层 lev_source 标明实际使用 balance 或 indicator。'
    if n in (17,26):info+=' CR1 用簇数修正及观测数减一相对残差自由度的修正，参数数按含全部固定效应的设计矩阵秩。'
    return f"# {k}　{title}\n\n{text}\n\n{info}\n\nevidence.csv 列为 {', '.join(keys+cols)}。模型代码 {model}。results[0] 字段为 {', '.join(fields)}。"

