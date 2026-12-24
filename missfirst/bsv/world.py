"""Reproducible synthetic IPv6 FRP ground truth for end-to-end experiments.

The world plants fully responsive prefixes (true FRPs) and non-responsive "trap"
regions under a set of BGP roots.  A subset of the FRPs are *known seeds*: they
form the historical coverage union ``U0`` and the candidate-generation hints.
The remaining FRPs are *new* and must be discovered under a packet budget.

The planted structure gives the method the exact target: a parent ``/root+12``
prefix is not fully responsive because one four-bit group is a trap, while a
few of its ``/56`` children are true FRPs.  A seed child is already known; its
siblings that are also FRPs carry positive marginal coverage ``|Q \\ U0|``.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from ipaddress import IPv6Network
from typing import List, Optional, Tuple

from .prefixes import Prefix, PREFIX_MASKS, child_prefix, format_prefix, parse_address
from .sampling import stable_seed


@dataclass(frozen=True)
class Root:
    prefix: str
    asn: int
    org: str = "org"
    category: str = "category"
    sub_category: str = "sub"

    @property
    def network_int(self) -> int:
        return int(IPv6Network(self.prefix, strict=False).network_address)

    @property
    def prefix_len(self) -> int:
        return int(self.prefix.rsplit("/", 1)[1])


@dataclass
class World:
    roots: List[Root]
    frp_prefixes: List[Prefix] = field(default_factory=list)   # all true FRPs
    seed_prefixes: List[Prefix] = field(default_factory=list)   # known FRPs (U0)
    traps: List[Tuple[Prefix, float]] = field(default_factory=list)
    background: float = 0.0
    _seed: int = 0

    def probe(self, address_text: str) -> bool:
        return self.probe_int(parse_address(address_text))

    def probe_int(self, address_int: int) -> bool:
        address_int &= (1 << 128) - 1
        for network_int, prefix_len in self.frp_prefixes:
            if address_int & PREFIX_MASKS[prefix_len] == network_int & PREFIX_MASKS[prefix_len]:
                return True
        for (network_int, prefix_len), rate in self.traps:
            if address_int & PREFIX_MASKS[prefix_len] == network_int & PREFIX_MASKS[prefix_len]:
                return self._hashed(address_int, network_int, prefix_len) < rate
        if self.background > 0:
            return self._hashed(address_int, self._seed, 0) < self.background
        return False

    @staticmethod
    def _hashed(address_int: int, network_int: int, prefix_len: int) -> float:
        return random.Random(stable_seed("world", network_int, prefix_len) ^ address_int).random()

    def contains_frp(self, prefix: Prefix) -> bool:
        network_int, prefix_len = prefix
        for frp_net, frp_len in self.frp_prefixes:
            if frp_len >= prefix_len and (frp_net & PREFIX_MASKS[prefix_len]) == (network_int & PREFIX_MASKS[prefix_len]):
                return True
        return False


def build_world(
    n_roots: int = 24,
    root_len: int = 40,
    parent_span: int = 12,
    seed: int = 20261224,
    *,
    child_frp_count: int = 3,
    seed_child_count: int = 1,
    trap_group: Optional[int] = None,
    background: float = 0.0,
) -> World:
    """Generate a reproducible world of seeded roots.

    Under each root a ``/root_len+parent_span`` parent is planted with
    ``child_frp_count`` fully responsive four-bit children.  The first
    ``seed_child_count`` of them are known seeds (historical coverage); the rest
    are new.  One four-bit group disjoint from the FRP children is a trap, so
    the parent fails its APD while its FRP children pass.
    """
    rng = random.Random(stable_seed("build_world", seed, n_roots, root_len, parent_span))
    roots: List[Root] = []
    frps: List[Prefix] = []
    seeds: List[Prefix] = []
    traps: List[Tuple[Prefix, float]] = []
    parent_len = root_len + parent_span
    if not 1 <= seed_child_count <= child_frp_count <= 16:
        raise ValueError("require 1 <= seed_child_count <= child_frp_count <= 16")

    for i in range(n_roots):
        root_int = (i + 1) << (128 - root_len)
        root_text = format_prefix(root_int, root_len)
        roots.append(Root(root_text, asn=64512 + (i % 64), org=f"org-{i % 4}",
                          category=f"cat-{i % 3}", sub_category=f"sub-{i % 5}"))

        parent = (root_int, parent_len)
        chosen = rng.sample(range(16), child_frp_count)
        for nibble in chosen:
            frps.append(child_prefix(parent, nibble))
        for nibble in chosen[:seed_child_count]:
            seeds.append(child_prefix(parent, nibble))

        good_groups = {nibble >> 2 for nibble in chosen}
        if len(good_groups) < 4:
            group = trap_group if trap_group is not None else next(g for g in range(4) if g not in good_groups)
            for nibble in range(group * 4, group * 4 + 4):
                if nibble not in chosen:
                    traps.append((child_prefix(parent, nibble), 0.0))

    return World(roots=roots, frp_prefixes=frps, seed_prefixes=seeds, traps=traps,
                 background=background, _seed=seed)
