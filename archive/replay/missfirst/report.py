import csv
import json


def save(config, result):
    config.output.mkdir(parents=True, exist_ok=True)
    for name, rows in result.items():
        with (config.output / f"{name}.csv").open("w",encoding="utf-8-sig",newline="") as f:
            if rows:
                writer = csv.DictWriter(f, rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
    metadata = {"source":config.source.name, "mode":"offline_replay", "tables":result}
    (config.output/"report.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False, allow_nan=False)+"\n",encoding="utf-8")
    checks = result["checkpoints"]
    differences = [r for r in checks if r["differing_fields"]]
    observed = [r for r in checks if r["recorded_new_addresses"] is not None]
    raw_matches = sum(int(r["recorded_new_addresses"]) == r["raw_sum"] for r in observed)
    net_matches = sum(int(r["recorded_new_addresses"]) == r["net_addresses"] for r in observed)
    lines = ["# MissFirst 离线回放", "", f"输入文件为 `{config.source.name}`。"
             "以下统计仅复算已有记录，不能证明输入来自真实测量。", "",
             f"共 {len(checks)} 个预算节点，核对 {sum(r['checked_fields'] for r in checks)} 个字段，"
             f"有 {len(differences)} 个节点存在差异。详见 [检查点表](checkpoints.csv)。", "",
             f"已有地址数的 {len(observed)} 个节点中，{raw_matches} 个与逐条累加值相等，"
             f"{net_matches} 个与净覆盖相等。这两类可以重合。"
             "表中 raw_sum 减去重复及包含量 duplicate_or_contained 得到并集 addresses，"
             "再减去历史交集 historical_overlap 得到 net_addresses。", "",
             "## 终点覆盖", "", "|协议|方法|记录报文量|确认次数|唯一 CIDR|净覆盖（10³¹ 地址）|",
             "|---|---|---:|---:|---:|---:|"]
    for r in result["endpoints"]:
        lines.append(f"|{r['protocol']}|{r['method']}|{r['packets']:,}|{r['events']:,}|"
                     f"{r['distinct']:,}|{r['net_1e31']:.6g}|")
    lines += ["", "净覆盖为历史与本次结果的地址并集减去历史地址并集。"
              "完整整数保存在 [JSON](report.json) 中。", "", "## 分项结果", ""]
    for k,label in [("overlap","相同协议、历史版本和成本下的目录重叠"),
                    ("calibration","留出集 Brier 损失"),("paired_costs","配对成本"),
                    ("retests","按长度及协议汇总的复测")]:
        lines.append(f"- [{label}]({k}.csv)，共 {len(result[k])} 行" if result[k]
                     else f"- {label}，无可用数据")
    (config.output/"README.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
