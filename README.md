# MissFirst

**The First Miss Matters: Failure-Guided Discovery of IPv6 Fully Responsive Prefixes**

> 本仓库是论文 **《The First Miss Matters: Failure-Guided Discovery of IPv6 Fully Responsive Prefixes》**（投稿 IEEE Transactions on Networking）的**官方代码实现**。

MissFirst 是一个 IPv6 **全响应前缀（Fully Responsive Prefix, FRP）发现系统**，核心是 **BSV（Budgeted Sequential Verification，预算约束下的分层序贯验证）** 框架。它的核心思想是：在固定报文预算下，用一次 16 路分层验证中的**首个失败（first miss）**来尽早结束失败轮、并把失败位置留作后续决策的证据，同时把每次确认的报文成本与它新覆盖的地址空间（去重后的 `|P \ U0|`）挂钩，从而在同等预算下比 Luori、Gungnir 发现更多的 FRP 覆盖。

---

## 目录结构

```
MissFirst/
├── missfirst/bsv/         # 主系统（BSV 引擎，本论文的核心代码）
│   ├── engine.py          # 外层预算调度 + 内层验证 + 报文账本
│   ├── verifier.py        # 局部序贯验证（首失败早停、按失败率排序槽位）
│   ├── candidates.py      # 候选生成（种子祖先/兄弟、供体迁移、探索轮转）
│   ├── calibration.py     # 16/48 包校准、条件频率估计、Brier 选尺度
│   ├── haar.py            # 16 槽失败率的 Haar 局部分解
│   ├── index.py           # 压缩前缀反例索引（PATRICIA）
│   ├── coverage.py        # 129 位安全地址并集 + 边际覆盖
│   ├── prober.py          # 可插拔发包模块（scapy / zmap / 合成）
│   ├── real_data.py       # 真实数据加载（BGP 快照 / 种子 / AS 元数据）
│   ├── run_real.py        # 实网测量命令行入口
│   ├── baselines.py       # Luori（ε-贪心 MCTS）与 Gungnir（全 16 轮）对照
│   └── experiment.py      # 合成端到端实验（无需网络）
├── missfirst/             # 早期固定顺序合成实验（保留）
├── math_checks/           # 停止时间数学恒等式校验
├── catalog.py             # 公开 FRP 目录离线统计
└── README.md
```

---

## 部署教程

### 第 0 步 · 环境要求

| 项 | 要求 |
|---|---|
| 操作系统 | Linux（Ubuntu 20.04+ / Debian / AlmaLinux 9 均可） |
| Python | **3.10 及以上**（代码只用标准库，无需第三方包） |
| IPv6 | 测量主机需有可用的**全局 IPv6 地址**（`ip -6 addr show` 确认） |
| 发包工具 | `scapy`（便携、低速率，起步/pilot 用）或 `zmap`（高速率、需 zmapv6 模块，主实验用） |
| 授权 | 只对你有权测量的网络发包 |

### 第 1 步 · 获取代码

```bash
git clone https://github.com/Lennon2100/MissFirst.git
```

### 第 2 步 · 准备数据

需要三样数据（**BGP 快照 + FRP 种子必需**，AS 元数据可选）：

| 数据 | 说明 | 来源 |
|---|---|---|
| BGP 快照 `*.pfx2as.gz` | BGP 公告前缀 + 起源 AS，作为搜索根（格式 `ip<TAB>长度<TAB>ASN`） | [CAIDA routeviews6-prefix2as](https://publicdata.caida.org/datasets/routing/routeviews6-prefix2as/) |
| 历史 FRP 种子 | 一行一个 IPv6 CIDR，作为候选提名和初始覆盖 U0 | [FRP-watcher](https://github.com/THUNAME/FRP-watcher) / [FRPList](https://github.com/ct-wei/FRPlist) |
| `as_org_category.csv`（可选） | AS → 组织/行业，用于供体迁移和归属 | Luori / Gungnir 仓库 |

**目录结构**（代码目录的上一级放 `results/` 和 `FRP_sources/`）：

```
~/fpr/
├── MissFirst/                              # git clone 的代码
├── results/
│   └── routeviews-rv6-20261017-1000.pfx2as.gz
└── FRP_sources/
    ├── FRP-watcher/server_gungnir/ICMPv6/*.txt    # ICMPv6 种子
    ├── FRP-watcher/server_gungnir/TCP80/*.txt     # TCP/80 种子
    └── Luori/Lookuptable/as_org_category.csv
```

> 从本机（Windows）传数据到服务器用 `scp`：
> ```powershell
> scp -r D:\...\results\routeviews-rv6-20261017-1000.pfx2as.gz root@<服务器IP>:/root/fpr/results/
> scp -r D:\...\FRP_sources\FRP-watcher\server_gungnir\ICMPv6 root@<服务器IP>:/root/fpr/FRP_sources/FRP-watcher/server_gungnir/
> scp -r D:\...\FRP_sources\FRP-watcher\server_gungnir\TCP80  root@<服务器IP>:/root/fpr/FRP_sources/FRP-watcher/server_gungnir/
> scp D:\...\FRP_sources\Luori\Lookuptable\as_org_category.csv root@<服务器IP>:/root/fpr/FRP_sources/Luori/Lookuptable/
> ```

### 第 3 步 · 安装发包依赖

```bash
# scapy（起步用）
apt install -y python3-scapy
# 或
pip3 install scapy
```

zmap 需要编译 zmapv6（含 `icmp6_echoscan` / `ipv6_tcp_synscan` 模块），主实验阶段再配。

### 第 4 步 · 跑测试验证环境

```bash
cd ~/fpr/MissFirst
python3 -m unittest discover -v
```

应看到 `Ran 38 tests ... OK`。

### 第 5 步 · 先跑 pilot（小预算验证发包）

```bash
cd ~/fpr/MissFirst
python3 -m missfirst.bsv.run_real \
  --bgp ../results/routeviews-rv6-20261017-1000.pfx2as.gz \
  --seeds ../FRP_sources/FRP-watcher/server_gungnir/ICMPv6/2026-03-11-ICMPv6.txt \
  --protocol icmp --budget 1000 --seed 20261224 --methods missfirst \
  --prober scapy --output-dir local/real-icmpv6
```

`--budget 1000` 是 pilot，跑通后再换主实验预算。

### 第 6 步 · 主实验

**ICMPv6 主实验** + **TCP/80 独立实验**，各跑 MissFirst / Luori / Gungnir：

```bash
# ICMPv6
python3 -m missfirst.bsv.run_real \
  --bgp ../results/routeviews-rv6-20261017-1000.pfx2as.gz \
  --seeds ../FRP_sources/FRP-watcher/server_gungnir/ICMPv6/2026-03-11-ICMPv6.txt \
  --as-meta ../FRP_sources/Luori/Lookuptable/as_org_category.csv \
  --protocol icmp --budget 205171712 --seed 20261224 \
  --methods missfirst,luori,gungnir \
  --prober zmap --interface eth0 --local-ipv6 <你的源IPv6> --zmap-path /usr/local/sbin/zmap \
  --output-dir local/real-icmpv6

# TCP/80
python3 -m missfirst.bsv.run_real \
  --bgp ../results/routeviews-rv6-20261017-1000.pfx2as.gz \
  --seeds ../FRP_sources/FRP-watcher/server_gungnir/TCP80/2026-03-11-TCP80.txt \
  --as-meta ../FRP_sources/Luori/Lookuptable/as_org_category.csv \
  --protocol tcp --port 80 --budget 205171712 --seed 20261224 \
  --methods missfirst,luori,gungnir \
  --prober zmap --interface eth0 --local-ipv6 <你的源IPv6> --zmap-path /usr/local/sbin/zmap \
  --output-dir local/real-tcp80
```

### 第 7 步 · 结果解读

每次运行在 `--output-dir` 下写出 `report.json`，关键字段：

| 字段 | 含义 |
|---|---|
| `methods.<方法>.total_packets` | 实际发送报文数 |
| `methods.<方法>.events` / `distinct` | 确认事件次数 / 去重 CIDR 数 |
| `methods.<方法>.net_coverage` | 新增去重地址覆盖（扣除历史 U0） |
| `methods.<方法>.packets_to_full_coverage` | 达到最终覆盖所需的报文数 |
| `methods.<方法>.coverage_curve` | 覆盖随预算增长的曲线（每确认一点） |
| `calibration.*` | 校准记录、留出 Brier 分数与所选尺度 |

---

## 方法概览（BSV）

MissFirst 把发现过程分成两层：

1. **候选生成**：从历史 FRP 种子提名种子祖先与沿链兄弟；无种子根用同类供体的相对位串迁移；保留无模板的探索轮转；全局按 CIDR 去重。
2. **四位搜索 + 2+2 APD**：常规每次扩展 4 位，候选 `P/ℓ` 的 16 路分层按前两位分 A/B/C/D 四组、后两位分 4 槽（共 16 个 `P/(ℓ+4)` 子层），每槽独立预抽一个地址。
3. **首失败早停**：内层验证按估计的条件失败概率排序槽位，首个失败即结束本轮（论文式 16/16 通过才确认）；失败地址写入压缩前缀反例索引，供含址查询和兄弟条件更新。
4. **预算调度**：外层用「新增覆盖 ÷ 预计剩余成本」排序候选，短计划前瞻比较，并用覆盖上界延期低价值候选（D18），确认后更新去重覆盖并集。
5. **校准与尺度**：16 包（父槽）或 48 包（父+两子）校准单元估计逐槽失败率与父子条件通过率，用 Haar 分解描述相邻子区偏离，按留出 Brier 分数选 pooled / 四组 / 16 槽尺度。

---

## 离线合成实验（无需网络）

在没网络/没发包权限的环境，可先跑合成端到端实验验证算法逻辑：

```bash
python3 -m missfirst.bsv --n-roots 24 --budget 8000 --output local/bsv/report.json
```

（合成结果：MissFirst 在 ~1.9k 包确认全部 48 个新 FRP，Gungnir 需 ~5.7k 包、Luori 在 8k 包内仅 8 个——量化首失败早停带来的报文节省。）

早期固定顺序停止时间的合成实验见 [missfirst/](missfirst/) 与 [math_checks/](math_checks/)，与本主系统无导入关系。

---

## 引用

```bibtex
@article{liao2026firstmiss,
  title   = {The First Miss Matters: Failure-Guided Discovery of IPv6 Fully Responsive Prefixes},
  author  = {Liao, Yuxuan and Yang, Tao and Hu, Ling and Hou, Bingnan and
             Luo, Yuchuan and Jian, Jie and Li, Xionglve and Cai, Zhiping},
  journal = {IEEE Transactions on Networking},
  note    = {submitted},
  year    = {2026}
}
```

更多实现细节见 [missfirst/bsv/README.md](missfirst/bsv/README.md)。
