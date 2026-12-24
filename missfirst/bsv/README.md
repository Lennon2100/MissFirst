# MissFirst BSV 引擎（Budgeted Sequential Verification）

本目录实现论文方法对应的完整实验代码：**可介入发包模块的候选生成、强化学习（四位树）搜索与自适应探测调度**。它把 `分层序贯验证方案.md` 与 D18 候选延期规格落地为一套从零实现、可端到端运行（合成/仿真）并可与 Luori、Gungnir 对照的引擎，全部使用 Python 3.10+ 标准库。

发包模块（probe backend）与地址/前缀工具沿用参考实现的整数掩码与 16 路分层约定：Gungnir 的 `adaptive_probe` / `zmapv6_runtime` 与 Luori 的 `Tools.prefix_to_sixteen` / `send_icmpv6`，但把算法状态全部改成 `(network_int, prefix_len)` 整数元组，避免热路径重复解析文本。

## 运行

从仓库根目录执行（无需第三方依赖）：

```powershell
python -B -m missfirst.bsv --n-roots 24 --budget 8000 --seed 20261224 --output local/bsv/report.json
python -B -m unittest discover -v
```

第一条命令在合成世界上运行 MissFirst、Gungnir、Luori 三个方法并输出 JSON 报告。

## 模块职责

| 模块 | 职责 |
|---|---|
| [prefixes](prefixes.py) | 规范 IPv6 前缀、16 路分层抽样、2+2 分组（A/B/C/D 与槽位） |
| [sampling](sampling.py) | 确定性 16 槽预抽样与稳定随机种子派生 |
| [coverage](coverage.py) | 129 位安全地址并集、边际覆盖 `w(Q)=|Q∖U|` |
| [index](index.py) | 路径压缩二叉前缀反例索引（PATRICIA，含址查询） |
| [world](world.py) | 可复现合成 FRP 真值（种子 + 新 FRP + 陷阱组） |
| [prober](prober.py) | 可插拔发包模块：`SyntheticProber` / `ZMapProber` / `ScapyProber` |
| [haar](haar.py) | 16 槽失败率的 Haar 局部分解 |
| [calibration](calibration.py) | 16/48 包校准单元、条件频率估计、留出 Brier 选尺度 |
| [candidates](candidates.py) | 候选生成：种子祖先/兄弟、供体迁移、探索轮转、全局去重 |
| [verifier](verifier.py) | 局部序贯验证：按条件失败率排序、首失败早停、尾和期望成本 |
| [engine](engine.py) | MissFirst 外层 BSV 调度 + 内层验证 + 报文账本 + 首失败索引 |
| [baselines](baselines.py) | Luori（ε-贪心 MCTS）与 Gungnir（全 16 轮验证）对照 |
| [experiment](experiment.py) | 端到端实验装配、对照与 JSON 报告 |

## 合成实验口径（诚实声明）

合成世界在每个 BGP 根下植入一个 `/52` 父前缀：`seed_child_count` 个已知 FRP 子前缀（历史种子，构成 U0），`child_frp_count - seed_child_count` 个待发现 FRP 子前缀，以及一个不响应陷阱组（使父前缀 16 路 APD 失败）。

- **U0 = 空集以外的种子并集**：种子前缀本身在历史覆盖 U0 中（确认边际覆盖为 0），新 FRP 才是发现目标。与真实部署把历史目录整体作为 U0 一致。
- **共享候选框架**：三个方法收到同一候选集（种子祖先 + 兄弟 + 探索），差异仅在搜索/验证与调度，隔离"首失败 + 早停 + 排序 + 预算调度"的贡献。真实端到端的各方法自有候选生成（Gungnir 模型预测、Luori MCTS）作为论文的"候选来源"消融另列。
- **基线用全 16 轮**：Luori/Gungnir 按论文口径发满 16 包再判 16/16；MissFirst 用早停。Gungnir 按"最具体优先"顺序（对应其预测-验证与粒度修正流程）。
- **校准另计**：MissFirst 的校准报文单独记账并在报告列出；等总预算口径下应把它并入 MissFirst 总成本。

主要结论（n_roots=24、预算 8000）：MissFirst 在 1,877 包确认全部 48 个新 FRP，Gungnir 需约 5,760 包，Luori 在 8,000 包内确认 8 个——量化了首失败早停与排序把节省的报文转成覆盖收益的机制。

## 真实发包接入

`SyntheticProber` 用于离线实验；`ZMapProber`（对应 Gungnir 的 zmapv6_runtime）与 `ScapyProber`（对应 Luori 的 send_icmpv6）在测量主机上按需实例化，惰性导入第三方包。引擎只依赖 `Prober` 最小接口，无需改动调度/搜索代码即可切换发包后端。
