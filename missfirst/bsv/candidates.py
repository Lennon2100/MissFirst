"""Candidate generation for MissFirst.

Four sources, following ``分层序贯验证方案`` §2:

1. seeded roots nominate seed ancestors at four-bit alignment and the sibling
   regions along those chains (including the seed itself);
2. unseeded roots transfer relative bit strings and lengths from comparable
   donor roots (matched by AS, then org, then category, then length);
3. exploration rotation nominates locations outside the templates;
4. the global queue deduplicates by CIDR and tracks source, sent packets, local
   group, and marginal coverage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .prefixes import Prefix, child_prefix, format_prefix, PREFIX_MASKS


@dataclass(frozen=True)
class Candidate:
    prefix: Prefix
    root: str
    source: str  # "seed" | "ancestor" | "sibling" | "donor" | "exploration"
    depth: int  # relative depth in bits below the root

    @property
    def key(self) -> Tuple[int, int]:
        return self.prefix


def _ancestors(seed: Prefix, root: Prefix) -> List[Prefix]:
    """Four-bit-aligned ancestors of ``seed`` strictly more specific than the
    root (the BGP root itself is the search frame, not a candidate)."""
    network_int, prefix_len = seed
    _, root_len = root
    out = [seed]
    length = prefix_len
    while length - 4 > root_len:
        length -= 4
        out.append((network_int & PREFIX_MASKS[length], length))
    return out


def seeded_candidates(root: Prefix, seeds: Iterable[Prefix]) -> List[Candidate]:
    """Nominate seed ancestors plus each ancestor's 16 four-bit siblings."""
    seen: Dict[Tuple[int, int], Candidate] = {}
    root_text = format_prefix(*root)
    _, root_len = root

    def add(prefix: Prefix, source: str) -> None:
        key = prefix
        if key not in seen:
            seen[key] = Candidate(prefix, root_text, source, prefix[1] - root_len)

    for seed in seeds:
        for ancestor in _ancestors(seed, root):
            add(ancestor, "ancestor" if ancestor != seed else "seed")
            if ancestor[1] + 4 <= 128:
                for nibble in range(16):
                    add(child_prefix(ancestor, nibble), "sibling")
    return sorted(seen.values(), key=lambda c: (c.depth, c.prefix))


def donor_candidates(
    root: Prefix,
    donor_patterns: Iterable[Tuple[int, int]],
) -> List[Candidate]:
    """Apply donor relative bit strings (value, length-below-root) to ``root``."""
    root_text = format_prefix(*root)
    _, root_len = root
    out: List[Candidate] = []
    for relative, rel_len in donor_patterns:
        length = root_len + rel_len
        if not root_len < length <= 128:
            continue
        network_int = root[0] | (relative << (128 - length))
        out.append(Candidate((network_int & PREFIX_MASKS[length], length), root_text, "donor", rel_len))
    return out


def donor_patterns(seed: Prefix, root: Prefix) -> Tuple[int, int]:
    """Relative bit string of a seed with respect to its root."""
    network_int, prefix_len = seed
    _, root_len = root
    rel_len = prefix_len - root_len
    if rel_len <= 0:
        return 0, 0
    relative = (network_int >> (128 - prefix_len)) & ((1 << rel_len) - 1)
    return relative, rel_len


def exploration_candidates(
    root: Prefix,
    depths: Iterable[int],
    rng,
    count: int = 1,
    exclude: Optional[Set[Tuple[int, int]]] = None,
) -> List[Candidate]:
    """Uniformly sample ``count`` un-nominated four-bit-aligned positions per depth."""
    root_text = format_prefix(*root)
    network_int, root_len = root
    exclude = exclude or set()
    out: List[Candidate] = []
    for depth in depths:
        length = root_len + depth
        if not root_len < length <= 124:
            continue
        for _ in range(count):
            value = rng.getrandbits(depth)
            prefix = (network_int | (value << (128 - length)), length)
            if prefix not in exclude:
                out.append(Candidate(prefix, root_text, "exploration", depth))
                exclude.add(prefix)
    return out


def dedup_candidates(candidates: Iterable[Candidate]) -> List[Candidate]:
    """Global CIDR deduplication; the first source wins for bookkeeping."""
    seen: Dict[Tuple[int, int], Candidate] = {}
    for candidate in candidates:
        if candidate.key not in seen:
            seen[candidate.key] = candidate
    return sorted(seen.values(), key=lambda c: (c.root, c.depth, c.prefix))
