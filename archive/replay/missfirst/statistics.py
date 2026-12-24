"""Descriptive scores for already observed outcomes. No model fitting."""
from collections import defaultdict
from statistics import fmean


def brier(data):
    groups = {r["calibration_id"]:(r["protocol"], r["has_seed"])
              for r in data.get("calibration_records", []) if r["split"] == "holdout"}
    errors = defaultdict(list)
    for row in data.get("heldout_predictions", []):
        y = row["observed_failure"]
        if y is None:
            continue
        group = groups[row["calibration_id"]]
        for model, p in row["predictions"].items():
            errors[group + (model,)].append((p-int(y))**2)
    for (protocol,seeded,model), values in sorted(errors.items()):
        yield dict(protocol=protocol, seeded=seeded, model=model, observations=len(values),
                   brier=fmean(values))


def paired_costs(data):
    groups = defaultdict(list)
    for category, field, cost in [("order_pairs","rounds","packets_sent"),
                                  ("dispatch_pairs","sides","child_packets")]:
        for pair in data.get(category, []):
            sides = {s["method"]:s[cost] for s in pair[field]}
            groups[category,pair["protocol"]].append(
                (sides["SharedEarlyStop"], sides["MissFirst"]))
    for (category,protocol), pairs in sorted(groups.items()):
        control, observed = map(sum,zip(*pairs))
        yield dict(comparison=category,protocol=protocol,pairs=len(pairs),
                   control_packets=control,missfirst_packets=observed,
                   mean_difference=(control-observed)/len(pairs),
                   reduction_pct=100*(control-observed)/control if control else None)


def retests(data):
    counts = defaultdict(lambda:[0,0,0,0])
    for row in data.get("retests", []):
        state = row["apd"]["end_state"]
        parent = row.get("boundary_parent") or {}
        for group in (row["group"],"all"):
            c = counts[row["protocol"],group]
            c[0] += 1
            c[1] += state in {"pass","fail"}
            c[2] += state == "pass"
            c[3] += state == "pass" and parent.get("end_state") == "fail"
    for (protocol,group),(n,done,passed,stable) in sorted(counts.items()):
        yield dict(protocol=protocol, group=group, selected=n, completed=done,
                   passed=passed, stable=stable, repeat_rate=passed/done if done else None)
