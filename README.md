# G-Econ_Harness

> [第二层 Course8 v2.8 冻结验收报告](03_Experiments/reports/Course8_v28_freeze/README.md) · [公开交付协议](01_Benchmark/route_a/modules8/public/PROTOCOL.md)

本地项目的总体实施方案与文献库使用说明保存在 `04_Documents/项目规划`。

面向经管实证研究的本地 Python 智能体与独立测评框架。控制器、工具和数据处理在本机运行，模型通过 OpenAI Python SDK 调用 DeepSeek API。真实任务可能向模型服务发送任务信息和工具结果，请先确认数据授权。

## 项目结构

| 目录 | 内容 |
|---|---|
| 01_Benchmark | DEV03 的 100 道开发题、数据包定义及评分程序，Course8 的 30 题开发集公开接口及评分逻辑 |
| 02_EconHarness | 智能体控制器、模型通信、研究工具、复核和单元测试 |
| 03_Experiments | 测评调度、Agent 适配器和离线分析脚本 |

## 本地试用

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
