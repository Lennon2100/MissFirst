"""Local Haar decomposition of the 16-slot failure profile.

The paper uses local Haar differences to describe deviations between adjacent
equal-sized subregions and to explain the choice of prediction scale (pooled /
four groups / sixteen slots).  The actual scale is selected by held-out Brier
loss; this module supplies the multi-scale decomposition used to report and
interpret those deviations.
"""

from __future__ import annotations

from typing import List, Sequence, Tuple


def haar_levels(values: Sequence[float]) -> Tuple[List[float], List[float], List[float]]:
    """Return ``(pooled, group_means, slot_values)`` for 16 slot values.

    ``pooled`` is the overall mean, ``group_means`` the four block means, and
    ``slot_values`` the sixteen raw values.  The Haar detail coefficients are
    the differences between each child block mean and its parent mean.
    """
    if len(values) != 16:
        raise ValueError("expected 16 slot values")
    overall = sum(values) / 16.0
    groups = [sum(values[g * 4 : g * 4 + 4]) / 4.0 for g in range(4)]
    return [overall], groups, list(values)


def haar_details(values: Sequence[float]) -> Tuple[List[float], List[float]]:
    """Two-level Haar detail coefficients for a 16-length signal.

    The first level holds the four deviations of each group mean from the
    overall mean; the second holds the 12 deviations of each slot from its
    group mean (with the last slot of each group implied by the others).
    """
    if len(values) != 16:
        raise ValueError("expected 16 slot values")
    overall = sum(values) / 16.0
    group_details: List[float] = []
    slot_details: List[float] = []
    for g in range(4):
        group_mean = sum(values[g * 4 : g * 4 + 4]) / 4.0
        group_details.append(group_mean - overall)
        for slot in values[g * 4 : g * 4 + 3]:
            slot_details.append(slot - group_mean)
    return group_details, slot_details
