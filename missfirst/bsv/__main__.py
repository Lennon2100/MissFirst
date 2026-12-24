"""Command-line entry point for the synthetic MissFirst experiment.

Usage (from the repository root)::

    python -B -m missfirst.bsv --seed 20261224 --n-roots 24 --budget 4000 \\
        --output local/bsv/report.json
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .experiment import ExperimentConfig, run_experiment, save_report


def main() -> None:
    defaults = ExperimentConfig()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=defaults.seed)
    parser.add_argument("--n-roots", type=int, default=defaults.n_roots)
    parser.add_argument("--root-len", type=int, default=defaults.root_len)
    parser.add_argument("--parent-span", type=int, default=defaults.parent_span)
    parser.add_argument("--child-frp-count", type=int, default=defaults.child_frp_count)
    parser.add_argument("--seed-child-count", type=int, default=defaults.seed_child_count)
    parser.add_argument("--budget", type=int, default=defaults.budget)
    parser.add_argument("--probe-type", default=defaults.probe_type)
    parser.add_argument("--exploration-fraction", type=float, default=defaults.exploration_fraction)
    parser.add_argument("--no-deferral", action="store_true")
    parser.add_argument("--min-match", type=int, default=defaults.min_match)
    parser.add_argument("--output", type=Path, default=Path("local/bsv/report.json"))
    args = parser.parse_args()

    config = ExperimentConfig(
        seed=args.seed,
        n_roots=args.n_roots,
        root_len=args.root_len,
        parent_span=args.parent_span,
        child_frp_count=args.child_frp_count,
        seed_child_count=args.seed_child_count,
        budget=args.budget,
        probe_type=args.probe_type,
        exploration_fraction=args.exploration_fraction,
        deferral=not args.no_deferral,
        min_match=args.min_match,
    )
    report = run_experiment(config)
    path = save_report(report, args.output)
    summary = report["methods"]
    print(f"output: {path}")
    for method, data in summary.items():
        print(
            f"{method:10} packets={data['total_packets']:>6} events={data['events']:>5} "
            f"distinct={data['distinct']:>5} net_coverage={data['net_coverage']} "
            f"to_full={data['packets_to_full_coverage']}"
        )
    print(
        f"calibration packets={report['calibration']['packets']} "
        f"selected_scale={report['calibration']['selected_scale']}"
    )


if __name__ == "__main__":
    main()
