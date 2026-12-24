"""Path-compressed binary prefix index over recorded failure addresses.

A leaf stores a full 128-bit address and references event records.  Compressed
edges skip runs of single-child nodes, so a containment query for a candidate
``Q`` retrieves every recorded event whose address starts with ``Q``'s bits
without materialising records for all its ancestors (PATRICIA; see the ToN
manuscript §Design "Calibration and the failure index" and Morrison 1968).
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple


def _bit(value: int, position: int) -> int:
    """Bit ``position`` (0 = most significant) of a 128-bit value."""
    return (value >> (127 - position)) & 1


def _first_diff_bit(a: int, b: int) -> int:
    """Index (0-based from MSB) of the most significant differing bit."""
    return 128 - (a ^ b).bit_length()


class _Node:
    __slots__ = ("bit", "left", "right", "events")

    def __init__(self, bit: Optional[int], left=None, right=None, events=None):
        self.bit = bit  # None for a leaf
        self.left = left
        self.right = right
        self.events = events  # leaf only: list of events


class CounterexampleIndex:
    """Insert full addresses, query events contained in a candidate prefix."""

    def __init__(self):
        self._root: Optional[_Node] = None

    def __len__(self) -> int:
        return self._count_events(self._root)

    @staticmethod
    def _count_events(node: Optional[_Node]) -> int:
        if node is None:
            return 0
        if node.bit is None:
            return len(node.events)
        return CounterexampleIndex._count_events(node.left) + CounterexampleIndex._count_events(node.right)

    def insert(self, address_int: int, event: Any) -> None:
        address_int &= (1 << 128) - 1
        if self._root is None:
            self._root = _Node(None, events=[(address_int, event)])
            return

        # Locate the leaf sharing the longest prefix with the new address.
        node = self._root
        while node.bit is not None:
            node = node.left if _bit(address_int, node.bit) == 0 else node.right
        leaf_key = node.events[0][0]
        if leaf_key == address_int:
            node.events.append((address_int, event))
            return

        diff = _first_diff_bit(leaf_key, address_int)

        # Re-descend to find the insertion point: the last node whose split bit
        # is above ``diff`` (bits strictly increase down the tree).  ``child``
        # is the node whose subtree contains the new key and the matched leaf,
        # and it becomes a child of the new internal node so no key is dropped.
        parent: Optional[_Node] = None
        child = self._root
        while child.bit is not None and child.bit < diff:
            parent = child
            child = child.left if _bit(address_int, child.bit) == 0 else child.right

        internal = _Node(diff)
        new_leaf = _Node(None, events=[(address_int, event)])
        if _bit(address_int, diff) == 0:
            internal.left = new_leaf
            internal.right = child
        else:
            internal.left = child
            internal.right = new_leaf

        if parent is None:
            self._root = internal
        elif parent.left is child:
            parent.left = internal
        else:
            parent.right = internal

    def query(self, network_int: int, prefix_len: int) -> List[Any]:
        """Events whose address is contained in the given prefix."""
        network_int &= PREFIX_MASK_HERE
        prefix_bits = network_int >> (128 - prefix_len) if prefix_len else 0
        results: List[Any] = []

        def collect(node: Optional[_Node]) -> None:
            if node is None:
                return
            if node.bit is None:
                address, _ = node.events[0]
                if (address >> (128 - prefix_len) if prefix_len else 0) == prefix_bits:
                    results.extend(event for _, event in node.events)
                return
            if node.bit < prefix_len:
                branch = _bit(network_int, node.bit)
                collect(node.left if branch == 0 else node.right)
            else:
                collect(node.left)
                collect(node.right)

        collect(self._root)
        return results


PREFIX_MASK_HERE = (1 << 128) - 1
