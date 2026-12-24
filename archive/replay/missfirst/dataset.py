"""Read the existing export. Ignore its precomputed figure and table data."""
import json
from dataclasses import dataclass

from catalog import prefix


@dataclass
class Run:
    name: str
    method: str
    protocol: str
    history_id: str
    history: set
    events: list
    checkpoints: dict
    packets: int


def read_export(path):
    with path.open(encoding="utf-8-sig") as f:
        return json.load(f)


def runs(data):
    history = {(h["protocol"], h["snapshot_id"]):
               {prefix(x["cidr"]) for x in h["entries"]}
               for h in data["historical_frp_snapshots"]}
    for cfg in data["run_configs"]:
        if cfg["study"] != "end_to_end":
            continue
        name, protocol = cfg["run_id"], cfg["protocol"]
        hid = cfg["historical_snapshot_id"]
        events = sorted((e["confirmed_at_total_packets"], prefix(e["cidr"]))
                        for e in data["confirmations"][name])
        points = {x["checkpoint"]:x for x in data.get("budget_checkpoints", [])
                  if x["run_id"] == name}
        yield Run(name, cfg["method"], protocol, hid, history[protocol, hid],
                  events, points, cfg["total_packets_sent"])
