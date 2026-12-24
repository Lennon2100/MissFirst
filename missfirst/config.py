from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WIDTH = 16
SCENARIOS = ("independent", "correlated", "four_zeros")


@dataclass(frozen=True)
class Config:
    rounds: int = 100_000
    seed: int = 20261224
    output: Path = ROOT / "local" / "synthetic"

    def __post_init__(self):
        if self.rounds < 1:
            raise ValueError("rounds must be positive")
