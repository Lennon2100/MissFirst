"""Budgeted Sequential Verification (BSV) engine for MissFirst.

This package implements the full MissFirst discovery system described in the
project specification (``分层序贯验证方案.md``) and the D18 candidate-deferral
extension, following the method of the ToN manuscript.  It reuses the integer
mask / 16-way stratified sampling conventions of the reference implementations
(``FRP_sources/Gungnir`` and ``FRP_sources/Luori``) but keeps all algorithmic
state in standard-library Python so that synthetic end-to-end experiments run
without third-party dependencies.
"""

__all__ = [
    "prefixes", "sampling", "coverage", "index", "world",
    "prober", "haar", "calibration", "candidates", "verifier",
    "engine", "baselines", "experiment", "real_data",
]
