# 从研究问题到可核验的交付物

## Benchmark 如何检验研究过程

[第一层](../01_Benchmark/benchmark/DEV03/tasks.json)用 100 道开发题检查数据提取、匹配、汇总和文件交付。[第二层](../01_Benchmark/route_a/modules8/public/PROTOCOL.md)用 30 道开发题检查样本构造、模型选择和估计输出。题目定义、执行器与评分程序分开维护。

例如 [T07](../01_Benchmark/route_a/modules8/tasks.py) 要求按证券配对相邻自然月，逐月做横截面回归。若某只证券缺少二月，直接按行移位会把一月和三月错误配对。只看平均斜率很难定位错误。逐月检查有效证券数、截距和斜率，可以把问题缩小到具体月份。

## Agent 如何组织工作

| 环节 | 实现入口 | 作用 |
|---|---|---|
| 任务执行 | [core](../02_EconHarness/src/core.py) | 组织模型请求、工具执行与反馈 |
| 数据理解 | [字段登记](../02_EconHarness/src/field_registry.py) · [数据工具](../02_EconHarness/src/data_tools.py) | 先核对字段，再处理样本 |
| 检查 | [自动审计](../02_EconHarness/src/auto_audit.py) · [独立复核](../02_EconHarness/src/independent_review.py) | 按配置检查过程和交付风险，复核意见与外部评分分开 |
| 项目延续 | [研究项目](../02_EconHarness/src/research_project.py) | 保存同一项目的资产和已确认口径 |
| 评测 | [调度程序](../03_Experiments/runner) · [第二层评分](../01_Benchmark/route_a/modules8/judge294.py) | 分开记录执行状态、评分版本和结果 |

[Windows 桌面端](../07_EconHarness_Desktop/app)提供研究执行、讨论和项目管理入口。公开的是界面与调用源码，未附可执行程序、图标、WebView2 运行环境、个人配置和工作区。桌面端依赖本机环境，仓库中的离线演示无需启动它。

## 复现边界

公开源码沿用首次提交进度前的 GitHub 路径。第二层的 T01 依赖本地 A01 材料，完整基准还需私有参考解。历史结果按执行时版本记录，不能当作当前主分支重新运行的成绩。更早的 [v2.8 验收记录](../03_Experiments/reports/Course8_v28_freeze/README.md)仅供追溯。
