"""Local sequential verification (the inner layer of BSV).

For one open candidate the verifier ranks unsent slots by estimated conditional
failure probability at the selected scale and reports the next slot to send.
The first miss closes the round.  The expected serial cost follows the
tail-sum identity of the manuscript (Eq. tail).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .calibration import CalibrationStore
from .prefixes import Prefix


@dataclass
class RoundState:
    candidate: Prefix
    addresses: Tuple[str, ...]
    round_index: int
    sent: Dict[int, int] = field(default_factory=dict)  # slot -> outcome (1 success / 0 failure)
    order: List[int] = field(default_factory=list)  # slots in sending order

    @property
    def unsent(self) -> List[int]:
        return [slot for slot in range(len(self.addresses)) if slot not in self.sent]

    @property
    def confirmed(self) -> bool:
        return len(self.sent) == len(self.addresses) and all(self.sent.values())

    @property
    def failed_slot(self) -> Optional[int]:
        for slot, outcome in self.sent.items():
            if outcome == 0:
                return slot
        return None

    @property
    def first_failure_position(self) -> Optional[int]:
        for position, slot in enumerate(self.order, 1):
            if self.sent.get(slot) == 0:
                return position
        return None


class Verifier:
    """Ranks the next slot for an open round using calibration evidence."""

    def __init__(self, store: CalibrationStore, probe_type: str, cohort: str):
        self.store = store
        self.probe_type = probe_type
        self.cohort = cohort
        self.scale = store.select_scale(probe_type, cohort) if store.units else "pooled"

    def _observed_successes(self, state: RoundState) -> Dict[int, int]:
        return {slot: outcome for slot, outcome in state.sent.items()}

    def failure_rates(self, state: RoundState) -> Dict[int, float]:
        return self.store.slot_failure_rates(
            self.probe_type, self.cohort, self.scale, observed=self._observed_successes(state)
        )

    def next_slot(self, state: RoundState, rng) -> Optional[int]:
        """Highest-failure-probability unsent slot, ties broken at random."""
        unsent = state.unsent
        if not unsent:
            return None
        rates = self.failure_rates(state)
        rng.shuffle(unsent)
        return max(unsent, key=lambda slot: rates.get(slot, 0.5))

    def planned_order(self, state: RoundState, rng) -> List[int]:
        """A full order of the remaining slots by descending failure rate."""
        order: List[int] = []
        working = list(state.unsent)
        rates = self.failure_rates(state)
        rng.shuffle(working)
        order = sorted(working, key=lambda s: rates.get(s, 0.5), reverse=True)
        return order

    def expected_remaining_cost(self, state: RoundState, rng) -> float:
        """Tail-sum expected number of further probes for the remaining slots.

        With failure probabilities ``p_s`` in planned order, the probability of
        needing the ``k``-th probe is the chance the first ``k-1`` all succeed.
        """
        remaining = state.unsent
        if not remaining:
            return 0.0
        rates = self.failure_rates(state)
        order = self.planned_order(state, rng)
        expected = 1.0
        success_product = 1.0
        for slot in order[:-1]:
            success_product *= 1.0 - rates.get(slot, 0.5)
            expected += success_product
        return expected
