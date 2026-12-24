from dataclasses import dataclass
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Config:
    source: Path
    output: Path
