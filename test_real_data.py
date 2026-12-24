import tempfile
import unittest
from pathlib import Path

from missfirst.bsv.engine import EngineConfig, MissFirstEngine
from missfirst.bsv.coverage import CoverageUnion
from missfirst.bsv.real_data import (
    build_candidate_frame,
    load_as_meta,
    load_bgp_roots,
    load_seed_catalog,
)


def _write(path, text):
    Path(path).write_text(text, encoding="utf-8")
    return path


class _AlwaysFalse:
    protocol = "icmp"
    def probe_one(self, address):
        return False
    def probe_many(self, addresses):
        return {a: False for a in addresses}


class TestRealData(unittest.TestCase):
    def _fixture(self, d):
        bgp = _write(Path(d) / "bgp.txt",
                     "2001:db8::\t32\t64512\n2001:db9::\t32\t64513\n2001:db8:0:0::\t48\t64512\n")
        seeds = _write(Path(d) / "seeds.txt",
                       "2001:db8:0:100::/56\n2001:db8:0:100:100::/60\n")
        meta = _write(Path(d) / "as_meta.csv",
                      "as,org_name,country,category,sub_category\n64512,OrgA,US,CatX,SubX\n")
        return bgp, seeds, meta

    def test_loaders(self):
        with tempfile.TemporaryDirectory() as d:
            bgp, seeds, meta = self._fixture(d)
            roots = load_bgp_roots(bgp)
            self.assertEqual(len(roots), 3)
            self.assertEqual(roots[0].asns, (64512,))
            self.assertEqual(load_seed_catalog(seeds)[0][1], 56)
            as_meta = load_as_meta(meta)
            self.assertEqual(as_meta[64512], ("OrgA", "CatX", "SubX"))

    def test_candidate_frame_seeded_and_donor(self):
        with tempfile.TemporaryDirectory() as d:
            bgp, seeds, _ = self._fixture(d)
            roots = load_bgp_roots(bgp)
            seeds_list = load_seed_catalog(seeds)
            cands = build_candidate_frame(roots, seeds_list, 1, 0.0)
            # The seed maps to 2001:db8:0:0::/48 (longest match), so it is
            # seeded; 2001:db8::/32 shares the AS and receives donor transfer;
            # 2001:db9::/32 (different AS) gets nothing.
            self.assertTrue(any(c.source == "sibling" for c in cands))
            self.assertTrue(any(c.source == "donor" and c.root == "2001:db8::/32" for c in cands))
            self.assertFalse(any(c.root == "2001:db9::/32" for c in cands))

    def test_engine_scales_over_large_frame(self):
        # A large candidate frame must terminate under a shortlist scheduler.
        class _C:
            def __init__(self, prefix):
                self.prefix = prefix
        from missfirst.bsv.prefixes import PREFIX_MASKS
        candidates = [_C(((i + 1) << (128 - 64), 64)) for i in range(5000)]
        cfg = EngineConfig(run_seed=1, probe_type="icmp", budget=256, cohort="icmp",
                           deferral=False, rank_cap=64, min_match=3)
        result = MissFirstEngine(_AlwaysFalse(), candidates, _empty_store(), cfg).run()
        self.assertEqual(result.total_packets, 256)
        self.assertEqual(len(result.confirmations), 0)


def _empty_store():
    from missfirst.bsv.calibration import CalibrationStore
    return CalibrationStore(min_match=3)


if __name__ == "__main__":
    unittest.main()
