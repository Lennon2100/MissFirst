"""Reference baselines for the synthetic comparison.

Both baselines share the same probe backend, candidate set, and 16/16
confirmation rule as MissFirst, and use full 16-probe rounds (no early stop),
matching the manuscript's end-to-end setup.

* Gungnir: full-round verification of predicted prefixes, with an optional
  granularity-correction pass.
* Luori: epsilon-greedy MCTS over the four-bit prefix tree, full round, with
  value backup and neighbour rewards following ``FRP_sources/Luori``.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .coverage import CoverageUnion
from .engine import RoundRecord, RunResult
from .prefixes import Prefix, PREFIX_MASKS, format_prefix
from .sampling import presample


def verify_full_round(prober, prefix: Prefix, run_seed: int, round_index: int):
    """Send a full 16-slot APD without early stop."""
    network_int, prefix_len = prefix
    addresses = presample(network_int, prefix_len, run_seed, prober.protocol, round_index)
    outcomes: Dict[int, int] = {}
    order = tuple(range(len(addresses)))
    for slot in order:
        outcomes[slot] = 1 if prober.probe_one(addresses[slot]) else 0
    return outcomes, order


def _first_failure(outcomes: Dict[int, int], order: Sequence[int]):
    for position, slot in enumerate(order, 1):
        if outcomes.get(slot) == 0:
            return slot, position
    return None, None


def _eligible(candidates: Sequence, coverage: CoverageUnion) -> List:
    return [c for c in candidates if coverage.marginal(c.prefix) > 0]


def run_gungnir(
    prober,
    candidates: Sequence,
    budget: int,
    run_seed: int,
    coverage: Optional[CoverageUnion] = None,
    *,
    granularity_correction: bool = False,
) -> RunResult:
    """Gungnir: verify predicted prefixes with full 16-probe rounds."""
    coverage = coverage or CoverageUnion()
    initial = coverage.size()
    result = RunResult(method="Gungnir", probe_type=prober.protocol, config={
        "budget": budget, "run_seed": run_seed, "granularity_correction": granularity_correction})
    checkpoints = _checkpoints(budget)
    sent = 0
    round_index = 0
    # Gungnir confirms predicted (specific) prefixes first, then corrects toward
    # shorter parents, so it probes most-specific candidates before ancestors.
    ordered = sorted(_eligible(candidates, coverage), key=lambda c: (-c.depth, c.prefix))
    for candidate in ordered:
        prefix = candidate.prefix
        if coverage.marginal(prefix) <= 0:
            continue
        if sent + 16 > budget:
            break
        outcomes, order = verify_full_round(prober, prefix, run_seed, round_index)
        sent += 16
        round_index += 1
        if all(outcomes.values()):
            added = coverage.marginal(prefix)
            coverage.add(prefix)
            result.confirmations.append((format_prefix(*prefix), sent, added))
            result.rounds.append(RoundRecord(
                round_index, format_prefix(*prefix), "confirmed", 16, None, None, added, sent))
        else:
            slot, position = _first_failure(outcomes, order)
            result.rounds.append(RoundRecord(
                round_index, format_prefix(*prefix), "failed", 16, slot, position, None, sent))
        for checkpoint in list(checkpoints):
            if sent >= checkpoint:
                result.checkpoints.append((sent, coverage.size() - initial))
                checkpoints.remove(checkpoint)
    result.total_packets = sent
    result.final_coverage = coverage.size() - initial
    return result


@dataclass
class _LuoriNode:
    prefix: Prefix
    nibble: int  # nibble leading to this node from its parent (-1 for root)
    parent: Optional["_LuoriNode"] = None
    children: List["_LuoriNode"] = field(default_factory=list)
    v_flag: int = 2  # 2 uncertain, 1 FRP, 0 not FRP
    n_k: int = 0
    n_p: int = 0
    v_k: float = 0.0
    v_p: float = 0.0


def _root_of(candidate) -> Prefix:
    network_int, prefix_len = candidate.prefix
    root_len = prefix_len - candidate.depth
    return network_int & PREFIX_MASKS[root_len], root_len


def _build_forest(candidates: Sequence) -> List[_LuoriNode]:
    """Build one four-bit tree per root from the shared candidate set."""
    nodes: Dict[Prefix, _LuoriNode] = {}
    roots: Dict[Prefix, _LuoriNode] = {}
    for candidate in candidates:
        prefix = candidate.prefix
        network_int, prefix_len = prefix
        root_prefix = _root_of(candidate)
        root = roots.get(root_prefix)
        if root is None:
            root = _LuoriNode(root_prefix, -1)
            roots[root_prefix] = root
            nodes[root_prefix] = root
        node = root
        length = root_prefix[1]
        while length < prefix_len:
            length += 4
            child_prefix = network_int & PREFIX_MASKS[length], length
            child = nodes.get(child_prefix)
            if child is None:
                nibble = (network_int >> (128 - length)) & 0xF
                child = _LuoriNode(child_prefix, nibble, parent=node)
                nodes[child_prefix] = child
                node.children.append(child)
            node = child
    return list(roots.values())


def _select_leaf(root: _LuoriNode, epsilon: float, rng) -> Optional[_LuoriNode]:
    node = root
    while node.children:
        if node.v_flag == 1:
            return None
        children = [c for c in node.children if c.v_flag == 2]
        if not children:
            # Every child is already resolved (FRP or failed); nothing to expand.
            return None
        if rng.random() < epsilon:
            node = _best_child(children, "p", rng)
        else:
            node = _best_child(children, "k", rng)
    return node


def _best_child(children: List[_LuoriNode], kind: str, rng) -> _LuoriNode:
    scored = []
    for child in children:
        if kind == "k":
            value = child.v_k / child.n_k if child.n_k else 0.0
        else:
            value = child.v_p / child.n_p if child.n_p else 0.0
        scored.append((value * abs(child.v_flag - 1), child))
    if not scored or max(pair[0] for pair in scored) <= 0:
        return children[rng.randrange(len(children))]
    return max(scored, key=lambda pair: pair[0])[1]


def _backup_frp(node: _LuoriNode) -> None:
    node.v_flag = 1
    current = node.parent
    while current is not None:
        current.n_k += 1
        current.v_k += 16
        _award_neighbours(current, node)
        current = current.parent


def _award_neighbours(parent: _LuoriNode, confirmed: _LuoriNode) -> None:
    for child in parent.children:
        if child is confirmed:
            continue
        distance = abs(child.nibble - confirmed.nibble)
        child.n_p += 1
        child.v_p += 16 - distance


def _backup_fail(node: _LuoriNode, responding: int) -> None:
    node.v_flag = 0
    current = node.parent
    while current is not None:
        current.n_k += 1
        current.v_k += responding
        current = current.parent


def run_luori(
    prober,
    candidates: Sequence,
    budget: int,
    run_seed: int,
    coverage: Optional[CoverageUnion] = None,
    *,
    epsilon: float = 0.3,
) -> RunResult:
    """Luori: epsilon-greedy MCTS over the four-bit tree, full 16-probe rounds."""
    coverage = coverage or CoverageUnion()
    initial = coverage.size()
    result = RunResult(method="Luori", probe_type=prober.protocol, config={
        "budget": budget, "run_seed": run_seed, "epsilon": epsilon})
    rng = random.Random(run_seed)

    root_list = _build_forest(_eligible(candidates, coverage))
    checkpoints = _checkpoints(budget)
    sent = 0
    round_index = 0

    while sent + 16 <= budget and root_list:
        root = root_list[rng.randrange(len(root_list))]
        leaf = _select_leaf(root, epsilon, rng)
        if leaf is None:
            root_list.remove(root)
            continue
        prefix = leaf.prefix
        if coverage.marginal(prefix) <= 0:
            leaf.v_flag = 1
            continue
        outcomes, order = verify_full_round(prober, prefix, run_seed, round_index)
        sent += 16
        round_index += 1
        if all(outcomes.values()):
            added = coverage.marginal(prefix)
            coverage.add(prefix)
            result.confirmations.append((format_prefix(*prefix), sent, added))
            result.rounds.append(RoundRecord(
                round_index, format_prefix(*prefix), "confirmed", 16, None, None, added, sent))
            _backup_frp(leaf)
        else:
            slot, position = _first_failure(outcomes, order)
            result.rounds.append(RoundRecord(
                round_index, format_prefix(*prefix), "failed", 16, slot, position, None, sent))
            _backup_fail(leaf, sum(outcomes.values()))
        for checkpoint in list(checkpoints):
            if sent >= checkpoint:
                result.checkpoints.append((sent, coverage.size() - initial))
                checkpoints.remove(checkpoint)

    result.total_packets = sent
    result.final_coverage = coverage.size() - initial
    return result


def _checkpoints(budget: int, fractions=(0.01, 0.05, 0.10, 0.25, 0.50, 1.0)) -> List[int]:
    return [int(budget * f) for f in fractions]
