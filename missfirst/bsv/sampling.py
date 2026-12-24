"""Deterministic 16-way presampling shared across experimental methods.

The 16 targets of a candidate round are presampled once and remain fixed for the
duration of the round, even when the scheduler changes their order or pauses the
round.  Presampling is seeded by the experiment seed, probe type, candidate CIDR
and round index so that different methods probing the same candidate draw the
same targets (see ``分层序贯验证方案`` §2).
"""

from __future__ import annotations

import hashlib
import random
from typing import Tuple

from .prefixes import Prefix, sample_address, sample_count


def stable_seed(*parts) -> int:
    """Deterministic, process-independent seed derivation.

    Python's built-in ``hash`` is salted for strings and must not be used to key
    reproducible experiments.  BLAKE2b over a canonical text encoding gives a
    stable 128-bit seed across runs and interpreters.  This is a deterministic
    key for reproducible sampling, not a security boundary.
    """
    text = "|".join(str(part) for part in parts).encode("utf-8")
    return int.from_bytes(hashlib.blake2b(text, digest_size=16).digest(), "big")


def candidate_seed(
    run_seed: int, probe_type: str, network_int: int, prefix_len: int, round_index: int
) -> int:
    return stable_seed("missfirst", run_seed, probe_type, network_int, prefix_len, round_index)


def presample(
    network_int: int,
    prefix_len: int,
    run_seed: int,
    probe_type: str,
    round_index: int,
) -> Tuple[str, ...]:
    """The fixed 16 stratum targets for one candidate round."""
    seed = candidate_seed(run_seed, probe_type, network_int, prefix_len, round_index)
    rng = random.Random(seed)
    return tuple(
        sample_address(network_int, prefix_len, slot, rng)
        for slot in range(sample_count(prefix_len))
    )
