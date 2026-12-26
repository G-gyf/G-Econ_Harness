## 回归任务接口（仅 T01）

- variables 依次记录因变量 roa、杠杆率 lev、规模 size 的 name、definition、lag（非负整数）。定义代码 end、average 代表期末、当期与上年末平均资产分母；debt_assets、ln_assets 分别代表负债与资产比、元计总资产自然对数。其他定义写明含义，暂未覆盖的方案单列。
- operations 每项有 type。join 填 keys（两项，财报字段名）、relation（如 1:1）；lag 填 unit（calendar_year 或 row）、by（列名）；outliers 填 method 和 columns（变量名数组）。raw 为原值，order01、order005 为整体每侧 1%、0.5% 的顺序统计量法，linear01、year_linear01 为整体或逐年每侧 1% 线性插值法。未操作可省略 outliers。保留原值供比对。
- samples[0] 含 balance、income、joined、valid、n、firms，表示覆盖目标及所需历史期的两表年末记录数、两表配对数、具备身份与有效财务变量的历史行数、最终观测数与企业数。findings 按 type、count 记录 identity_unmatched、missing_financial、no_prior，分别为缺身份行数、历史匹配财报中三项原始财务数值缺失单元格数、有效历史行中缺有效上年配对的行数。
- models[0] 含 estimator（混合 OLS 记 pooled_ols）、intercept（布尔）、y、x（核心变量在前）、fe（数组）、cov（企业单向聚类含常规有限样本修正记 firm_cr1，其余如实记录）。results[0] 含 n、firms、beta、se、r2、significant（杠杆系数双侧 5% 正态检验）、summary。summary 按 roa、lev、size 分别给出 count、mean、std（样本）、min、25%、50%、75%、max，四分位用线性插值。
- panel.csv 列 firm_id,year,before_roa,before_lev,before_size,roa,lev,size。before_ 为对应分析样本预处理前的值。unmatched.csv 列 Stkcd,year，记录历史财报中未能匹配企业身份的观测。
