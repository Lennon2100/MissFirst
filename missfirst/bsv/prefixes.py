"""Canonical IPv6 prefix and 16-way stratified sampling primitives.

All scheduling state is kept as ``(network_int, prefix_len)`` tuples so the
engine works with arbitrary-precision integers (129-bit-safe) and never has to
re-parse text inside hot loops.  The address-sampling convention matches
Gungnir's ``adaptive_probe._sample_address`` and Luori's ``prefix_to_sixteen``:
the 16 strata of a prefix ``P/l`` are its 16 four-bit children, indexed by a
slot ``0..15`` whose top two bits select one of four groups ``A..D`` and whose
bottom two bits select the slot inside the group.
"""

from __future__ import annotations

import ipaddress
import secrets
from typing import Iterable, Tuple

Prefix = Tuple[int, int]  # (network_int, prefix_len)

# mask[length] clears the host bits of a length-bit prefix.
PREFIX_MASKS: Tuple[int, ...] = tuple(
    ((1 << length) - 1) << (128 - length) for length in range(129)
)

GROUP_NAMES = "ABCD"


def parse_prefix(text: str) -> Prefix:
    network = ipaddress.ip_network(text, strict=False)
    if network.version != 6:
        raise ValueError(f"not an IPv6 prefix: {text!r}")
    return int(network.network_address), network.prefixlen


def parse_prefixes(texts: Iterable[str]) -> Tuple[Prefix, ...]:
    return tuple(parse_prefix(t) for t in texts)


def format_prefix(network_int: int, prefix_len: int) -> str:
    if not 0 <= prefix_len <= 128:
        raise ValueError(f"prefix length out of range: {prefix_len}")
    masked = network_int & PREFIX_MASKS[prefix_len]
    return f"{ipaddress.IPv6Address(masked)}/{prefix_len}"


def parse_address(text: str) -> int:
    return int(ipaddress.IPv6Address(text.strip()))


def format_address(address_int: int) -> str:
    return str(ipaddress.IPv6Address(address_int & ((1 << 128) - 1)))


def sample_count(prefix_len: int) -> int:
    """Number of distinct four-bit strata available under a prefix."""
    if not 0 <= prefix_len <= 128:
        raise ValueError(f"prefix length out of range: {prefix_len}")
    return min(16, 1 << (128 - prefix_len))


def child_prefix(parent: Prefix, nibble: int) -> Prefix:
    """The ``nibble``-th four-bit child (a more specific prefix)."""
    network_int, prefix_len = parent
    if not 0 <= nibble < 16:
        raise ValueError(f"nibble out of range: {nibble}")
    new_len = prefix_len + 4
    if new_len > 128:
        raise ValueError(f"cannot expand a /{prefix_len} by four bits")
    return network_int | (nibble << (128 - new_len)), new_len


def group_index(slot: int) -> int:
    """Group ``0..3`` (A..D) for a 0..15 slot."""
    return slot >> 2


def group_name(slot: int) -> str:
    return GROUP_NAMES[group_index(slot)]


def slot_in_group(slot: int) -> int:
    return slot & 3


def sample_address(
    network_int: int,
    prefix_len: int,
    slot: int,
    rng: "random.Random | None" = None,
) -> str:
    """One uniformly drawn address from the ``slot``-th stratum of ``P/l``."""
    import random

    count = sample_count(prefix_len)
    if not 0 <= slot < count:
        raise ValueError(f"slot out of range: {slot}")
    host_bits = 128 - prefix_len
    if host_bits >= 4:
        value = (network_int & PREFIX_MASKS[prefix_len]) | (slot << (host_bits - 4))
        if host_bits > 4:
            draw = rng.getrandbits(host_bits - 4) if rng is not None else secrets.randbits(host_bits - 4)
            value |= draw
    else:
        value = (network_int & PREFIX_MASKS[prefix_len]) + slot
    return format_address(value)
