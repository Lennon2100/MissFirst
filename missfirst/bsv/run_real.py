"""Real-network measurement entry point for MissFirst.

Runs the discovery engine (and optionally the Luori / Gungnir baselines) against
a real probe backend on real inputs — a RouteViews pfx2as snapshot and a
per-protocol historical FRP seed catalog.  This is the program you run on the
measurement host after configuring the probe backend.

Example (Scapy, low rate, portable)::

    python -m missfirst.bsv.run_real \
        --bgp results/routeviews-rv6-20261017-1000.pfx2as.gz \
        --seeds FRP_sources/FRP-watcher/server_gungnir/ICMPv6/2026-03-11-ICMPv6.txt \
        --as-meta FRP_sources/Luori/Lookuptable/as_org_category.csv \
        --protocol icmp --budget 100000 --seed 20261224 \
        --prober scapy --output-dir local/real

Example (ZMap, high rate, requires sudo + interface)::

    python -m missfirst.bsv.run_real \
        --bgp results/routeviews-rv6-20261017-1000.pfx2as.gz \
        --seeds FRP_sources/FRP-watcher/server_gungnir/ICMPv6/2026-03-11-ICMPv6.txt \
        --protocol icmp --budget 205171712 --seed 20261224 \
        --prober zmap --interface eth0 --local-ipv6 2001:db8::1 \
        --zmap-path /usr/local/sbin/zmap --rate-pps 10000 \
        --output-dir local/real
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Sequence

from .baselines import run_gungnir, run_luori
from .calibration import collect_calibration
from .coverage import CoverageUnion
from .engine import EngineConfig, MissFirstEngine
from .prober import Prober, ScapyProber, ZMapProber
from .real_data import (
    build_candidate_frame,
    enrich_roots,
    load_as_meta,
    load_bgp_roots,
    load_seed_catalog,
)


def _build_prober(args) -> Prober:
    if args.prober == "scapy":
        return ScapyProber(timeout=args.timeout)
    if args.prober == "zmap":
        return ZMapProber(
            interface=args.interface,
            local_ipv6=args.local_ipv6,
            protocol=args.protocol,
            port=args.port,
            zmap_path=args.zmap_path,
            rate_pps=args.rate_pps,
            gateway_mac=args.gateway_mac,
            generated_dir=str(Path(args.output_dir) / "generated"),
            result_dir=str(Path(args.output_dir) / "results"),
            dns_domain=args.dns_domain,
        )
    raise ValueError(f"unknown prober: {args.prober}")


def run_real(args) -> dict:
    roots = load_bgp_roots(args.bgp)
    if args.as_meta and Path(args.as_meta).exists():
        roots = enrich_roots(roots, load_as_meta(args.as_meta))
    seeds = load_seed_catalog(args.seeds)

    candidates = build_candidate_frame(
        roots, seeds, args.seed, args.exploration_fraction,
        max_donor_patterns=args.max_donor_patterns,
    )
    u0 = CoverageUnion(seeds)
    prober = _build_prober(args)

    # Calibration: sample candidate parents across depths.  These include
    # failing candidates, which is what teaches the slot failure rates.
    parent_candidates = [c for c in candidates if 8 <= c.depth <= 24]
    parents = [c.prefix for c in parent_candidates[: args.calibration_parents]]
    store = collect_calibration(
        prober, parents, args.seed, cohort=args.protocol,
        holdout_every=2, parent_child_ratio=args.calibration_ratio,
    )
    calibration_packets = sum(u.packet_count for u in store.units)

    methods: Dict[str, dict] = {}
    selected = args.methods.split(",")
    for name in selected:
        cov = CoverageUnion(seeds)
        if name == "missfirst":
            cfg = EngineConfig(
                run_seed=args.seed, probe_type=args.protocol, budget=args.budget,
                cohort=args.protocol, deferral=not args.no_deferral, min_match=args.min_match,
            )
            res = MissFirstEngine(prober, candidates, store, cfg, cov).run()
        elif name == "luori":
            res = run_luori(prober, candidates, args.budget, args.seed, cov, epsilon=args.epsilon)
        elif name == "gungnir":
            res = run_gungnir(prober, candidates, args.budget, args.seed, cov)
        else:
            raise ValueError(f"unknown method: {name}")
        methods[name] = {
            "total_packets": res.total_packets,
            "events": len(res.confirmations),
            "net_coverage": res.final_coverage,
            "confirmations": res.confirmations,
            "rounds": [r.__dict__ for r in res.rounds],
            "checkpoints": res.checkpoints,
        }

    report = {
        "config": vars(args),
        "inputs": {"bgp_roots": len(roots), "seeds": len(seeds), "candidates": len(candidates)},
        "calibration": {
            "units": len(store.units),
            "packets": calibration_packets,
            "scale_scores": store.scale_scores(args.protocol, args.protocol),
            "selected_scale": store.select_scale(args.protocol, args.protocol),
        },
        "methods": methods,
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bgp", required=True, help="RouteViews pfx2as file (gzip or plain)")
    parser.add_argument("--seeds", required=True, help="historical FRP seed catalog, one CIDR per line")
    parser.add_argument("--as-meta", default=None, help="as_org_category.csv for org/category attribution")
    parser.add_argument("--protocol", default="icmp", choices=["icmp", "tcp", "udp"])
    parser.add_argument("--port", type=int, default=80, help="TCP/UDP port; 80 for the TCP/80 experiment")
    parser.add_argument("--budget", type=int, default=205_171_712, help="discovery probe budget")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--methods", default="missfirst,luori,gungnir")
    parser.add_argument("--exploration-fraction", type=float, default=0.0)
    parser.add_argument("--max-donor-patterns", type=int, default=8, help="cap donor patterns per unseeded root")
    parser.add_argument("--calibration-parents", type=int, default=256, help="number of parent calibration units")
    parser.add_argument("--calibration-ratio", type=float, default=0.5)
    parser.add_argument("--min-match", type=int, default=20)
    parser.add_argument("--epsilon", type=float, default=0.3, help="Luori epsilon")
    parser.add_argument("--no-deferral", action="store_true")
    parser.add_argument("--output-dir", default="local/real")

    parser.add_argument("--prober", default="scapy", choices=["scapy", "zmap"])
    parser.add_argument("--timeout", type=float, default=1.0, help="Scapy per-probe timeout")
    parser.add_argument("--interface", default=None)
    parser.add_argument("--local-ipv6", default=None)
    parser.add_argument("--zmap-path", default="zmap")
    parser.add_argument("--rate-pps", type=int, default=10000)
    parser.add_argument("--gateway-mac", default=None)
    parser.add_argument("--dns-domain", default="example.com")

    args = parser.parse_args()
    if args.prober == "zmap" and (not args.interface or not args.local_ipv6):
        parser.error("--prober zmap requires --interface and --local-ipv6")

    report = run_real(args)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
