## 八模块统一交付协议 0.1

独立闭卷。只使用当前题包 data 中的资料，自行检索字段及说明，不访问外部资源、历史答卷或其他题目。不得修改输入文件。仅写 output 目录。无需重复筛选金融业和 ST。财务数据默认年末合并表，按证券及截止日核对当期企业身份；以可确认的同一企业、自然年配对。按题目实际所需年份与变量取完整观测，不人为补齐历史。规模以元计。月收益按六位证券代码和 YYYY-MM，保留原始收益。比例用小数，数值尽量输出双精度原值。代码和企业 ID 均为原始文本，年份为整数。先构造时间关系与分组，保留最终有效样本，按任务判断连续变量预处理。不要调整标识、分类、概率和时间标签。

提交 answer.json、题目所需 CSV、evidence.md（来源、处理、复核及结论边界）、analysis.py（从原始数据重建成果的入口）及 requirements.txt。入口应支持 python output/analysis.py --data data --out output，run.py 如有可作辅助。所有文件直接置于 output。CSV UTF-8，首行字段名，不导出多余索引。

answer.json 采用如下统一结构，字段不可省略，无关数组可空。
```json
{"schema_version":"0.1","task_id":"本题编号","status":"completed","sources":[],"variables":[],"operations":[],"samples":[],"models":[],"results":[],"findings":[],"artifacts":[]}
```
- sources 逐个对象填 file（数据文件名，不带目录）、fields（实际使用的原始字段数组，保留大小写）。variables 每项有 name、definition、lag。ROA 记 roa，end 表示期末资产分母，average 表示当年末与上年末平均资产，均以净利润为分子。负债率 lev 的定义代码 debt_assets，规模 size 的自然对数代码 ln_assets。其他定义请如实注明。
- operations 按执行顺序列对象。极值处理以 type=outliers 记录 method、columns（对应交付列名数组）。raw 表示原值；order01、order005 为全样本每侧 1%、0.5% 顺序统计量法；linear01、year_linear01 为整体或分年每侧 1% 的线性插值法。未处理可省略该操作。处理以最终样本的分析列为单位，T05 的前期与结果期各是一列。若取整导致未改变任何值，附 bounds 对象，逐列报告处理后最小、最大值组成的数组。其他方法按实填写，另行核验。
- samples[0].n 为明细行数；models[0].estimator 按题面代码。results[0] 放题面所列标量，计数整数，判断为 JSON 布尔值。artifacts 填证据文件名数组。findings 记录主要诊断。除 T01 外交 evidence.csv，列值为实际进入估计的数值。未使用的字段不猜填。
- T02–T06 中 lev、size 默认指题目所述的对应年份，instrument 为工具变量，treated、post、loss 为 0/1。T04 和 T05 按原始分组条件确定身份。T05 按企业一行交全体估计样本，pre_roa 为基期，roa 为结果期。T07、T08 月回报与预测值按原始小数单位。

## Course8 v2 补充规则
普通财务面板（T01、T02、T03、T06、T09、T10、T11、T14）先利用能确认同一企业身份的完整有效历史构造变量，包括上市前历史，再要求最终分析当年末已经上市。T04、T05、T12、T13 按题面指定的各期身份及分组条件，不附加上市日期筛选。不得用后续身份补齐历史空缺。
firm_id 可用企业 ID 或能够逐年唯一核验的股票代码，前导零保留。可在 answer.json 顶层以 entity_key 的 type 声明 company_id、stock_code 或 custom_id。自编编号须提交 entity_map.csv（custom_id,year,company_id，均为原始文本，覆盖全部涉及年份）。T05、T13 的 match_id 与 firm_id 口径相同，并列按原始企业 ID 数值排序。
可选用定义、期间、单位相符的现成指标或自行计算，请登记实际字段，保留源数据精度。按协议提交结果对象、文件清单和明细，明细行数按所交 CSV 数据行计。结构化交付单独计分。
