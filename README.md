# EconHarness · 经济学实证研究智能体与评测框架

**第一次进度提交 · 2026-12-29**　[实验报告](04_Documents/progress.md) · [技术设计](04_Documents/design.md) · [离线示例](examples/README.md) · [首次快照](https://github.com/G-gyf/G-Econ_Harness/tree/progress-01)

经济学实证研究中，一次错误的跨期匹配就可能改变回归样本。EconHarness 尝试让智能体在给出结论的同时，交付能被检查的样本、计算过程和结果文件。项目关注两个问题：这些检查能减少多少错误？为此需要增加多少时间和模型调用？

## 已完成的两层评测

| 开发集 | 检查内容 | 阶段结果 |
|---|---|---|
| [第一层 · 100 题](01_Benchmark/benchmark/DEV03/tasks.json) | 数据提取、合并、统计与交付 | EconHarness H1.7.1 与 DSH 均通过 99 题 |
| [第二层 · 30 题](01_Benchmark/route_a/modules8/public/PROTOCOL.md) | 样本构造、计量方法与数值结果 | Course8 v2.9.4 复评下，EconHarness 客观折百分为 87.55 |

### 第一层 · 完成同一组任务需要多久？

```text
DSH        █████████████████████████  12.67 小时   99/100
H1.6.1     ████████▍                   4.22 小时   98/100
H1.7.1     ███████                     3.55 小时   99/100
```

图中为选入记录的累计耗时，H1.7.1 含两道补测，不含原异常等待和重试开销。第一层已接近满分，因此第二层进一步考察研究方法和样本处理。

### 第二层 · 三个系统在综合任务上的表现

| pilot_6 历史答卷 | DeepSeek | EconHarness | WorkBuddy |
|---|---:|---:|---:|
| 共同 30 题客观折百分 | 87.95 | 87.55 | 86.44 |

EconHarness 比 DeepSeek 低 0.40 分，比 WorkBuddy 高 1.11 分。三者均分接近，尚无证据表明自研系统在综合任务上稳定领先。上述均为开发集历史结果，不代表未见题表现。详见[异常执行、共同题复算、Token 用量与离线消融](04_Documents/progress.md)。

## 系统如何工作

```mermaid
flowchart TD
  A[研究者或评测调度器] --> B[研究问题与可用数据]
  B --> C[Agent 理解任务并制定步骤]
  C --> D[本地工具检查字段与执行分析]
  D --> E[自动检查与可选独立复核]
  E -->|发现问题| C
  E -->|完成交付| F[样本明细、统计结果与报告]
  F --> G[研究者查看]
  F -->|评测模式| H[独立评分程序]
  H --> I[正确性、耗时与用量分析]
```

[主控制器](02_EconHarness/src/core.py)和研究工具在本机运行。主 Agent 和独立 Reviewer 通过 OpenAI Python SDK 调用 DeepSeek API。云端请求可能包含任务信息与工具结果，使用前需确认数据授权。

![桌面端新建研究首页](04_Documents/desktop.png)

*桌面端首页由[界面源码](07_EconHarness_Desktop/app/index.html)离线渲染，未连接个人工作区。*

## 一分钟体验模拟分析

在仓库根目录运行以下命令。仅需 Python 3.10 标准库，无需联网或配置密钥。

```bash
python examples/demo.py
```

```text
rows=60  used=57  dropped=3
intercept=0.121501  leverage=-0.084781
```

[示例](examples/README.md)使用 12 家虚拟企业的五年面板，展示样本筛选和 OLS 估计。它独立演示计算步骤，不调用模型。仓库未提供真实企业数据。

## 接下来四周

复核低分题的样本和变量定义，分开检验字段反馈与复核机制，再按共同题比较准确率、耗时和用量。后续进度在本仓库更新。[查看分周安排](04_Documents/progress.md)

## 本地试用智能体


在 Windows 下使用 Python 3.10，在仓库根目录执行以下命令。建议使用独立虚拟环境。

```powershell
python -m pip install -r 02_EconHarness/src/requirements.txt
python -B -X utf8 02_EconHarness/src/core.py --help
python -B -X utf8 -m unittest discover -s 02_EconHarness/src
```

真实模型调用需在本地设置环境变量 `DEEPSEEK_API_KEY`，并显式允许云端请求和本地 Python 执行。请仅在可信环境中运行，执行审计无法提供操作系统级隔离。

## 公开版本范围

Course8 的 `course8-v2.8` 标签标记公开源码和验收报告。完整启动器、评分与封存验证还依赖本地 A01、参考解生成模块、授权数据、私有评分材料及审计目录。公开仓库不含这些材料，无法单独运行完整第二层测评。

公开代码不包含授权数据库、评分私有文件、运行日志、历史归档及课程材料。完整测评需要另行配置 `01_Benchmark/benchmark/DEV03/shared` 数据和 `01_Benchmark/evaluator/dev03` 下的 gold.json、hashes.json、评分表及配套文件。依赖历史批次的对照与回放功能还需相应记录。只使用智能体时无需准备题库。
