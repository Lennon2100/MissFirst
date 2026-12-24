# MissFirst · 实验代码

本仓库包含两套独立代码：

- **完整系统**：[missfirst/bsv](missfirst/bsv/README.md) 实现论文的 MissFirst/BSV 方法——可介入发包模块的候选生成、四位树强化学习搜索、16 路 2+2 APD 确认、首失败反馈、覆盖去重调度、校准与 Haar 尺度选择、压缩前缀反例索引和 D18 候选延期，并附 Luori（ε-贪心 MCTS）与 Gungnir（全 16 轮验证）对照。全部使用 Python 3.10+ 标准库，可在合成世界上端到端运行。
- **固定顺序合成实验**：本 README 其余部分描述的早期原型，验证固定顺序下 16 位串的停止时间分布。

```powershell
python -B -m missfirst.bsv --n-roots 24 --budget 8000 --output local/bsv/report.json
python -B -m unittest discover -v
```

## 固定顺序合成实验

使用 Python 3.10 及以上的标准库。数据由程序从零生成，不读取历史导出、路由数据或公开目录。此处的样本均为抽象二进制串。

## 运行

从仓库根目录执行。

```powershell
python -B -m missfirst
python -B -m missfirst --rounds 1000000 --seed 20261224 --output local/manual
python -B -m missfirst.benchmark
python -B -m unittest -v
python -B -m unittest discover -s math_checks -v
```

第一条命令每组生成十万个样本。第二条指定每组样本数和基础种子，三组种子依次加 0、1、2。输出目录中的 summary.csv 和 summary.json 在重跑时更新。JSON 另含 16 个位置的首次零频数，全一串单独统计。所有默认输出位于已被 Git 忽略的 local/synthetic。测试不需要本地数据。

## 问题与对照

设 T 为 16 位串从左至右首次出现零的位置，全一串的 T 也为 16。计数时区分最后一位首次出现零和全一。三组每个位置出现零的边际概率均为 1/4，区别在于同一串中的依赖关系。

|组|生成分布|前 j 位没有零的概率|
|---|---|---|
|independent|各位置独立| (3/4)ʲ |
|correlated|等概率取全一串或均匀随机串| (1 + 2⁻ʲ)/2 |
|four_zeros|在所有恰含四个零的串中均匀取样| C(16−j,4)/C(16,4) |

理论均值为上述概率从 j=0 到 15 的和。将每项乘以 2j+1 后求和得到二阶矩。标准误使用理论方差和独立样本数。测试另行枚举 65,536 个串并按概率加权，使用有理数验证三组精确均值。蒙特卡洛样本均值允许有随机误差。

每个样本先完整生成，再统计固定顺序的停止位置。fixed_cost 和 stopping_cost 分别为 16 倍样本数及 T 的总和，均为数学计数，不能当作程序耗时或报文量。没有保存历史序列或两两比较矩阵。

## 代码与实测

|模块|职责|
|---|---|
|[config](missfirst/config.py)、[入口](missfirst/__main__.py)|命令行、固定实验设置|
|[synthetic](missfirst/synthetic.py)|逐串生成样本|
|[theory](missfirst/theory.py)|用分数计算精确矩|
|[statistics](missfirst/statistics.py)、[controller](missfirst/controller.py)|聚合直方图，比较理论值与仿真值|
|[report](missfirst/report.py)、[benchmark](missfirst/benchmark.py)|输出统计表，在独立子进程测量资源|

本地 Windows 11、Python 3.12.0，每档重复三次，各次使用相同种子。耗时为生成、统计和理论计算的墙钟中位数，排除进程启动和写文件。峰值为三个进程中最大的工作集，包含解释器及报告输出。文件大小为单次 JSON 和 CSV 的字节数之和，不含基准表。

|三组总样本|耗时（秒）|峰值 MiB|输出字节|
|---:|---:|---:|---:|
|30,000|0.0405|21.01|2,637|
|300,000|0.4342|20.99|2,710|
|3,000,000|4.3619|20.89|2,799|

每组一百万次时，三组均值分别为 3.953455、8.996853 和 3.399298，理论值分别约为 3.959910、8.999985 和 3.400000。结果体现相关性对固定顺序停止时间的影响。宽度固定为 16 时，时间随样本数线性增长，计数器个数固定，整数位宽随样本数对数增长。没有测量候选树、模型训练、在线调度或网络开销。

## 其他材料

旧程序保留在 [archive/replay](archive/replay/)，与新模块没有导入关系。旧文档中的目录位置以归档前为准。原有 math_checks、历史论文汇总、目录对比和预算报告仍保留，主入口不调用这些工具。旧程序的默认输出位置也已被忽略。
