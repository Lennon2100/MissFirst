"""End-to-end synthetic experiment: MissFirst vs Luori vs Gungnir."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .baselines import run_gungnir, run_luori
from .calibration import collect_calibration
from .candidates import (
    Candidate,
    dedup_candidates,
    donor_candidates,
    donor_patterns,
    exploration_candidates,
    seeded_candidates,
)
from .coverage import CoverageUnion, union_size
from .engine import EngineConfig, MissFirstEngine
from .prefixes import Prefix, PREFIX_MASKS, format_prefix
from .prober import SyntheticProber
from .world import World, build_world


@dataclass
class ExperimentConfig:
    seed: int = 20261224
    n_roots: int = 24
    root_len: int = 40
    parent_span: int = 12
    child_frp_count: int = 3
    seed_child_count: int = 1
    budget: int = 4_000
    probe_type: str = "icmp"
    cohort: str = ""
    exploration_fraction: float = 0.0
    deferral: bool = True
    min_match: int = 3
    calibration_ratio: float = 0.5
    calibration_holdout_every: int = 2


def _root_for(seed: Prefix, roots: Sequence[Prefix]) -> Optional[Prefix]:
    network_int, _ = seed
    for root in roots:
        r_net, r_len = root
        if network_int & PREFIX_MASKS[r_len] == r_net & PREFIX_MASKS[r_len]:
            return root
    return None


def generate_candidates(
    roots: Sequence[Prefix],
    seeds: Sequence[Prefix],
    run_seed: int,
    exploration_fraction: float = 0.0,
    unseeded_roots: Sequence[Prefix] = (),
) -> List[Candidate]:
    """Nominate candidates from seeds, donor transfer, and exploration."""
    rng = random.Random(run_seed)
    seeds_by_root: Dict[Prefix, List[Prefix]] = {}
    for seed in seeds:
        root = _root_for(seed, roots)
        if root is not None:
            seeds_by_root.setdefault(root, []).append(seed)

    generated: List[Candidate] = []
    donors = [
        (root, donor_patterns(seed, root))
        for root, root_seeds in seeds_by_root.items()
        for seed in root_seeds
    ]
    for root in roots:
        root_seeds = seeds_by_root.get(root, [])
        generated.extend(seeded_candidates(root, root_seeds))
        if root in set(unseeded_roots) and donors:
            generated.extend(donor_candidates(root, [p for _, p in donors]))

    # Exploration allocation across all roots.
    if exploration_fraction > 0:
        exclude = {c.key for c in generated}
        depths = range(4, 125, 4)
        for root in roots:
            generated.extend(
                exploration_candidates(root, depths, rng, count=1, exclude=exclude)
            )
    return dedup_candidates(generated)


def run_experiment(config: ExperimentConfig) -> dict:
    world = build_world(
        n_roots=config.n_roots,
        root_len=config.root_len,
        parent_span=config.parent_span,
        seed=config.seed,
        child_frp_count=config.child_frp_count,
        seed_child_count=config.seed_child_count,
    )
    prober = SyntheticProber(world, config.probe_type)
    roots = [(r.network_int, r.prefix_len) for r in world.roots]
    seeds = world.seed_prefixes
    u0 = CoverageUnion(seeds)
    u0_size = u0.size()

    candidates = generate_candidates(
        roots, seeds, config.seed, config.exploration_fraction
    )

    # Calibration on the planted parent prefixes (the /52 ancestors of seeds).
    parent_len = config.root_len + config.parent_span
    parents = sorted({(s[0] & PREFIX_MASKS[parent_len], parent_len) for s in seeds})
    store = collect_calibration(
        prober, parents, config.seed, cohort=config.cohort,
        holdout_every=config.calibration_holdout_every,
        parent_child_ratio=config.calibration_ratio,
    )
    calibration_packets = sum(u.packet_count for u in store.units)

    def fresh_coverage() -> CoverageUnion:
        return CoverageUnion(seeds)

    results = {}
    for method, runner in (
        ("MissFirst", lambda: run_missfirst(prober, candidates, store, config, fresh_coverage())),
        ("Gungnir", lambda: run_gungnir(prober, candidates, config.budget, config.seed, fresh_coverage())),
        ("Luori", lambda: run_luori(prober, candidates, config.budget, config.seed, fresh_coverage(), epsilon=0.3)),
    ):
        results[method] = runner()

    return assemble_report(config, world, seeds, candidates, store, calibration_packets, u0_size, results)


def run_missfirst(prober, candidates, store, config: ExperimentConfig, coverage: CoverageUnion):
    engine_config = EngineConfig(
        run_seed=config.seed,
        probe_type=config.probe_type,
        budget=config.budget,
        cohort=config.cohort,
        exploration_fraction=config.exploration_fraction,
        deferral=config.deferral,
        min_match=config.min_match,
    )
    return MissFirstEngine(prober, candidates, store, engine_config, coverage).run()


def assemble_report(
    config: ExperimentConfig,
    world: World,
    seeds: Sequence[Prefix],
    candidates: Sequence[Candidate],
    store,
    calibration_packets: int,
    u0_size: int,
    results: Dict,
) -> dict:
    new_frps = [p for p in world.frp_prefixes if p not in set(seeds)]
    new_frp_size = union_size(new_frps)
    scale_scores = store.scale_scores(config.probe_type, config.cohort)
    selected_scale = store.select_scale(config.probe_type, config.cohort)

    methods = {}
    for method, result in results.items():
        distinct = len({cidr for cidr, _, _ in result.confirmations})
        # Cumulative coverage curve sampled at every confirmation.
        cumulative = 0
        curve = []
        packets_to_full = None
        for cidr, packets, added in result.confirmations:
            cumulative += added
            curve.append([packets, cumulative])
            packets_to_full = packets
        methods[method] = {
            "method": method,
            "total_packets": result.total_packets,
            "events": len(result.confirmations),
            "distinct": distinct,
            "net_coverage": result.final_coverage,
            "packets_to_full_coverage": packets_to_full,
            "coverage_curve": curve,
            "checkpoints": result.checkpoints,
            "confirmations": result.confirmations,
            "rounds": [
                r.__dict__ for r in result.rounds
            ],
        }

    return {
        "config": config.__dict__,
        "world": {
            "n_roots": len(world.roots),
            "frp_count": len(world.frp_prefixes),
            "seed_count": len(seeds),
            "new_frp_count": len(new_frps),
            "new_frp_coverage": new_frp_size,
            "u0_coverage": u0_size,
        },
        "candidate_count": len(candidates),
        "calibration": {
            "units": len(store.units),
            "packets": calibration_packets,
            "scale_scores": scale_scores,
            "selected_scale": selected_scale,
        },
        "methods": methods,
    }


def save_report(report: dict, output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    (output).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return output
