from itertools import combinations

from .dataset import read_export, runs
from .replay import compare_runs, trajectory
from .statistics import brier, paired_costs, retests
from .report import save


def analyze(data):
    completed = list(runs(data))
    curves = [list(trajectory(run)) for run in completed]
    comparisons = [compare_runs(a,b) for a,b in combinations(completed,2)
                   if a.protocol == b.protocol and a.history_id == b.history_id
                   and a.packets == b.packets]
    return {
        "endpoints": [curve[-1] for curve in curves],
        "checkpoints": [row for curve in curves for row in curve],
        "overlap": comparisons,
        "calibration": list(brier(data)),
        "paired_costs": list(paired_costs(data)),
        "retests": list(retests(data)),
    }


def execute(config):
    result = analyze(read_export(config.source))
    save(config, result)
    return result
