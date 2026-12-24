"""Real measurement input loading: BGP snapshot, FRP seed catalogs, AS metadata.

Reads the RouteViews ``pfx2as`` snapshot, per-protocol historical FRP catalogs
and the ``as_org_category`` lookup table, then builds the candidate frame that
``MissFirstEngine`` consumes.  This layer is pure data parsing — no packets are
sent — so it runs and is tested on any host, including this one.
"""
from __future__ import annotations

import csv
import gzip
from dataclasses import dataclass
from ipaddress import IPv6Network
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .candidates import (
    Candidate,
    dedup_candidates,
    donor_candidates,
    donor_patterns,
    exploration_candidates,
    seeded_candidates,
)
from .prefixes import Prefix, PREFIX_MASKS, format_prefix, parse_prefix


@dataclass
class BgpRoot:
    prefix: Prefix
    asns: Tuple[int, ...]
    org: str = ""
    category: str = ""
    sub_category: str = ""

    @property
    def primary_asn(self) -> int:
        return self.asns[0] if self.asns else 0


def _open(path, mode="rt"):
    path = Path(path)
    return gzip.open(path, mode, encoding="ascii") if path.suffix == ".gz" else path.open(mode, encoding="ascii")


def load_bgp_roots(path) -> List[BgpRoot]:
    """Parse a RouteViews ``ip<TAB>length<TAB>asn`` pfx2as file (gzip or plain)."""
    roots: List[BgpRoot] = []
    with _open(path) as f:
        for line in f:
            parts = line.split()
            if len(parts) < 3:
                continue
            address, length_text, origins = parts[0], parts[1], parts[2]
            length = int(length_text)
            network = IPv6Network(f"{address}/{length}", strict=False)
            network_int = int(network.network_address)
            asns = tuple(int(tok) for tok in origins.replace("_", ",").split(",") if tok)
            roots.append(BgpRoot((network_int, length), asns))
    return roots


def load_seed_catalog(path) -> List[Prefix]:
    """Parse an FRP catalog: one CIDR per line, ``#`` comments allowed."""
    seeds: List[Prefix] = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            text = line.partition("#")[0].strip()
            if text:
                seeds.append(parse_prefix(text))
    return seeds


def load_as_meta(path) -> Dict[int, Tuple[str, str, str]]:
    """Parse ``as_org_category.csv`` into ``asn -> (org, category, sub_category)``."""
    meta: Dict[int, Tuple[str, str, str]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                asn = int(row["as"])
            except (KeyError, ValueError):
                continue
            meta[asn] = (
                row.get("org_name", ""),
                row.get("category", ""),
                row.get("sub_category", ""),
            )
    return meta


def enrich_roots(roots: List[BgpRoot], meta: Dict[int, Tuple[str, str, str]]) -> List[BgpRoot]:
    for root in roots:
        org, category, sub = meta.get(root.primary_asn, ("", "", ""))
        root.org, root.category, root.sub_category = org, category, sub
    return roots


def _longest_matching_root(prefix: Prefix, roots: Sequence[BgpRoot]) -> Optional[BgpRoot]:
    network_int, prefix_len = prefix
    best: Optional[BgpRoot] = None
    for root in roots:
        r_net, r_len = root.prefix
        if r_len <= prefix_len and (network_int & PREFIX_MASKS[r_len]) == (r_net & PREFIX_MASKS[r_len]):
            if best is None or r_len > best.prefix[1]:
                best = root
    return best


def build_candidate_frame(
    roots: Sequence[BgpRoot],
    seeds: Sequence[Prefix],
    run_seed: int,
    exploration_fraction: float = 0.0,
    max_depth: int = 124,
    max_donor_patterns: int = 8,
) -> List[Candidate]:
    """Nominate candidates from seeds (ancestors + siblings) and donor transfer.

    Seeds map to their longest matching BGP root.  Roots with seeds use the
    seeded chain; roots without seeds transfer donor patterns from comparable
    roots (same AS, then org, then category), capped at ``max_donor_patterns``
    per root to keep the frame tractable.
    """
    import random

    rng = random.Random(run_seed)
    seeds_by_root: Dict[Prefix, List[Prefix]] = {}
    for seed in seeds:
        root = _longest_matching_root(seed, roots)
        if root is not None:
            seeds_by_root.setdefault(root.prefix, []).append(seed)

    # Donor patterns grouped by ASN / org / category for unseeded transfer.
    donors_by_asn: Dict[int, List[Tuple[int, int]]] = {}
    donors_by_org: Dict[str, List[Tuple[int, int]]] = {}
    donors_by_category: Dict[str, List[Tuple[int, int]]] = {}
    for root in roots:
        root_seeds = seeds_by_root.get(root.prefix, [])
        if not root_seeds:
            continue
        patterns = [donor_patterns(seed, root.prefix) for seed in root_seeds]
        donors_by_asn.setdefault(root.primary_asn, []).extend(patterns)
        if root.org:
            donors_by_org.setdefault(root.org, []).extend(patterns)
        if root.category:
            donors_by_category.setdefault(root.category, []).extend(patterns)

    generated: List[Candidate] = []
    for root in roots:
        root_seeds = seeds_by_root.get(root.prefix, [])
        if root_seeds:
            generated.extend(seeded_candidates(root.prefix, root_seeds))
        else:
            patterns = (
                donors_by_asn.get(root.primary_asn)
                or donors_by_org.get(root.org)
                or donors_by_category.get(root.category)
                or []
            )
            if patterns:
                generated.extend(donor_candidates(root.prefix, patterns[:max_donor_patterns]))

    if exploration_fraction > 0:
        exclude = {c.key for c in generated}
        depths = range(4, max_depth + 1, 4)
        for root in roots:
            generated.extend(
                exploration_candidates(root.prefix, depths, rng, count=1, exclude=exclude)
            )
    return dedup_candidates(generated)
