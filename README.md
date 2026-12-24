# MissFirst 独立实验项目

## 运行离线实验

在本目录使用 Python 3.10 或更新版本。无需安装第三方包。默认示例只使用文档保留地址，结果写到已被 Git 忽略的 local 目录。

```powershell
python -B -m missfirst
python -B -m unittest -v
```

本工作区另有一份来源尚未核实的历史导出。复算时运行以下命令。

```powershell
python -B -m missfirst --input ../results/data/plot-data.json
```

默认输出到 `local/<输入文件名去扩展名>/`，可用 `--output` 指定单独的结果目录。重复运行会更新该目录的同名报告。先读 README.md，精确整数见 report.json。运行不访问网络，不产生探测目标，也不训练模型。

|模块|职责|
|---|---|
|missfirst/config.py、__main__.py|输入输出配置与命令行入口|
|missfirst/dataset.py|读取已完成的实验及对应协议历史目录|
|missfirst/controller.py|组织六张结果表，按相同协议、历史版本和成本配对|
|missfirst/replay.py|按完成计数回放预算节点，复算去重并集、历史交集和净增量|
|missfirst/statistics.py|留出集评分、已记录的配对成本与分层复测|
|missfirst/report.py|Markdown、CSV 和 JSON 导出|

最小输入见 [demo.json](examples/demo.json)。核心字段为 run_configs、historical_frp_snapshots 和 confirmations。没有 budget_checkpoints 时仅重算终点。可选的 calibration_records、heldout_predictions、order_pairs、dispatch_pairs、retests 按本地导出格式读取，缺少时分项表为空。未观测标签不参与 Brier 计算。校准记录与预测按 calibration_id 对齐。配对组按 SharedEarlyStop 和 MissFirst 分别汇总。复测只将 pass 和 fail 纳入完成分母。历史重叠按两个地址集合的交集计算，精确 CIDR Jaccard 按扣历史前的条目集合计算。

输入中已有的制图汇总不参与计算。原始记录的 new_ipv6_addresses 与复算值分列输出。仅能验证给定记录之间的关系，不能恢复缺失日志或证明真实发包。

## 论文预算与历史参照

参见 [ICNP 2025 原表、预算及比较口径](references/gungnir_icnp2025/README.md)。仅依赖 Python 标准库，原论文的汇总数据随代码提供。以下命令在项目根目录执行，无需下载公开前缀清单。

```powershell
python -B -m unittest -v
python -B budget_report.py
```

本地结果放在 `local/`，模板见 [local_runs_template.csv](references/gungnir_icnp2025/local_runs_template.csv)。准备好汇总表后可生成并列报告。

```powershell
python -B budget_report.py --runs local/runs.csv --output local/comparison.csv
```

仅在本地保留第三方数据、BGP 输入和运行结果。现有 `FRP_sources` 和 `results` 位于本项目的上一级。项目内的 [忽略规则](.gitignore) 以本目录为 Git 根。历史论文的汇总数字可公开复核，不含原始清单。

## 本地公开目录分析

当前范围为离线复核。只读工作区的 BGP 快照、公开目录或已有结果，不运行第三方程序。没有修改论文、原数据和项目共享记忆。暂不复现两个基线。

## 使用

在本目录用 Python 3.10 以上版本执行，无第三方依赖。

```powershell
python -B -m unittest -v
python -B catalog.py
python -B catalog.py first.txt second.txt
```

最后一条用于比较两份已有的 IPv6 CIDR 清单，每行一个前缀，可用 # 注释。输出只有汇总数字。A、B 顺序与输入顺序相同。only_a 和 only_b 是地址数。单份文件中的重复事件不重复计入地址并集。CIDR 以数字网络地址和长度为准，主机位归零。outer 表示去除被其他前缀包含的项目后剩余的条数，不对相邻前缀做聚合。

[本次结果](report.json) 以本地 watcher 版本 c55388d 为准。默认比较双方最后一个共同的文件日期，A 为协议未注明的 Luori，B 为对应的 Gungnir 文件。JSON 的 ICMPv6 和 TCP80 只表示 B 的协议。两个目录都为空时地址 Jaccard 未定义。大整数应以任意精度整数读取。

## 数据和口径

使用 [2026-10-17 10:00 文件](../results/routeviews-rv6-20261017-1000.pfx2as.gz)。其解压内容与两个副本逐字节相同。265,667 条不同公告中 152,322 条位于其他公告之内。统计公告数量时保留全部，统计地址体积时按并集计算。37,519 个不同起源 ASN 按逗号和下划线拆分后去重。4,740 行含多个 ASN，未将其中任何一个自动认定为唯一归属。

本机 Windows、Python 3.12，执行默认统计约 2.1 秒，独立复跑的进程峰值工作集约 83 MiB。含 BGP 汇总与两个同日文件对的统计，不含算法运行及模型训练。离线地址并集采用排序后单次遍历，时间 O(n log n)，空间 O(n)，n 为规范化后不同 CIDR 数。无需存储任意两个前缀的比较矩阵。

## 各类结论所需证据

|研究问题|保留的数据|限制|
|---|---|---|
|目录规模、交集与独有覆盖|清单、版本、时间、协议、判据、结果集合含义|只有目录时能做描述性比较，不能推算成本|
|完整预算下的新增覆盖|再加同一历史集合、实际总成本、各方法可比的输入与判据|单次自身结果不能证明优于基线|
|预算曲线|各检查点的累计成本与覆盖，或按完成时点记录确认事件和累计成本|终点清单无法恢复中间变化|
|首次失败与决策贡献|专门的配对实验、可比样本、分组成本和结果|一条执行轨迹无法给出未选决策的实际代价|

Luori 的 2024 论文比较覆盖、AS、路由前缀和重叠。其 [节点](../FRP_sources/Luori/MCTS_Search/MCTS_node/MCTS_Node.py) 保存局部统计，采用[树状态回传](../FRP_sources/Luori/MCTS_Search/Strategy.py)，没有观察到全部历史序列的两两比较。[默认配置](../FRP_sources/Luori/MCTS_Search/config.py) 与论文分组设定不完全一致，不能把当前仓库直接标为 ToN 2026 完整复现。Gungnir 将预测与验证、粒度校正分开。见[周期发布说明](../FRP_sources/FRP-watcher/README.zh.md#L107)，部分更新复用历史结果，不能以文件日期推断当日重新生成了全部候选。详见[此前的源码审计](../FRP_sources/数据来源与源码审计.md)。

最新发布与同日发布分别报告。公开目录与自身结果的差异只能说明集合差异，差距大小不能代替同预算验证。若没有基线原始日志，暂不报告相对效率。
