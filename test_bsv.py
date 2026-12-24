import random
import unittest

from missfirst.bsv.baselines import run_gungnir, run_luori
from missfirst.bsv.calibration import CalibrationStore, collect_calibration
from missfirst.bsv.candidates import (
    _ancestors,
    donor_candidates,
    donor_patterns,
    seeded_candidates,
)
from missfirst.bsv.coverage import CoverageUnion
from missfirst.bsv.engine import EngineConfig, MissFirstEngine
from missfirst.bsv.experiment import ExperimentConfig, generate_candidates, run_experiment
from missfirst.bsv.prefixes import PREFIX_MASKS, format_prefix, parse_prefix
from missfirst.bsv.prober import SyntheticProber
from missfirst.bsv.sampling import presample
from missfirst.bsv.verifier import RoundState, Verifier
from missfirst.bsv.world import build_world


def _small_world(n=8, seed=1):
    return build_world(n_roots=n, seed=seed, child_frp_count=3, seed_child_count=1)


class TestCandidates(unittest.TestCase):
    def test_ancestors_exclude_root(self):
        root = parse_prefix("2001:db8::/40")
        seed = parse_prefix("2001:db8:0:100::/56")
        ancestors = _ancestors(seed, root)
        self.assertEqual([a[1] for a in ancestors], [56, 52, 48, 44])
        self.assertNotIn(40, [a[1] for a in ancestors])

    def test_seeded_generates_frp_siblings(self):
        world = _small_world()
        roots = [(r.network_int, r.prefix_len) for r in world.roots]
        seeds = world.seed_prefixes
        cands = generate_candidates(roots, seeds, 1, 0.0)
        new_frps = {f for f in world.frp_prefixes if f not in set(seeds)}
        cand_prefixes = {c.prefix for c in cands}
        self.assertTrue(new_frps <= cand_prefixes, "new FRPs must be nominated as siblings")

    def test_donor_transfer(self):
        # A donor seed's relative bit pattern transfers to another root.
        donor_root = parse_prefix("2001:db8::/40")
        target_root = parse_prefix("2001:db9::/40")
        seed = parse_prefix("2001:db8:0:100::/56")
        rel, rel_len = donor_patterns(seed, donor_root)
        cands = donor_candidates(target_root, [(rel, rel_len)])
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].prefix, parse_prefix("2001:db9:0:100::/56"))
        self.assertEqual(cands[0].source, "donor")


class TestCalibration(unittest.TestCase):
    def test_collect_and_scale_selection(self):
        world = _small_world(6)
        prober = SyntheticProber(world, "icmp")
        parents = sorted({(s[0] & PREFIX_MASKS[52], 52) for s in world.seed_prefixes})
        store = collect_calibration(prober, parents, 7, cohort="icmp",
                                    holdout_every=2, parent_child_ratio=0.5)
        self.assertTrue(store.units)
        scores = store.scale_scores("icmp", "icmp")
        self.assertTrue(all(0.0 <= v <= 1.0 for v in scores.values()))
        self.assertIn(store.select_scale("icmp", "icmp"), ("pooled", "groups", "slots"))

    def test_child_pass_rate(self):
        store = CalibrationStore(min_match=1)
        from missfirst.bsv.calibration import CalibrationUnit
        child = parse_prefix("2001:db8:0:100::/56")
        parent = parse_prefix("2001:db8::/52")
        store.add(CalibrationUnit("u1", "parent_child", "icmp", "c", parent, "uniform_pair",
                                  {s: 1 for s in range(16)}, tuple(range(16)),
                                  (child,), {child: 1}, False))
        self.assertEqual(store.child_pass_rate("icmp", "c", child, {}), 1.0)


class TestVerifier(unittest.TestCase):
    def test_orders_trap_group_first(self):
        world = _small_world(12)
        prober = SyntheticProber(world, "icmp")
        parents = sorted({(s[0] & PREFIX_MASKS[52], 52) for s in world.seed_prefixes})
        store = collect_calibration(prober, parents, 3, cohort="icmp", parent_child_ratio=0.0)
        verifier = Verifier(store, "icmp", "icmp")
        parent = parents[0]
        addresses = presample(parent[0], parent[1], 3, "icmp", 0)
        state = RoundState(parent, addresses, 0)
        order = verifier.planned_order(state, random.Random(0))
        rates = verifier.failure_rates(state)
        # The first slot in the learned order should have the highest failure rate.
        self.assertGreaterEqual(rates[order[0]], rates[order[1]])


class TestEngine(unittest.TestCase):
    def test_missfirst_confirms_new_frps(self):
        world = _small_world(6, seed=5)
        prober = SyntheticProber(world, "icmp")
        roots = [(r.network_int, r.prefix_len) for r in world.roots]
        seeds = world.seed_prefixes
        cands = generate_candidates(roots, seeds, 5, 0.0)
        parents = sorted({(s[0] & PREFIX_MASKS[52], 52) for s in seeds})
        store = collect_calibration(prober, parents, 5, cohort="icmp", parent_child_ratio=0.5)
        cfg = EngineConfig(run_seed=5, probe_type="icmp", budget=2000, cohort="icmp",
                           deferral=True, min_match=3)
        result = MissFirstEngine(prober, cands, store, cfg, CoverageUnion(seeds)).run()
        new_frp_count = len({f for f in world.frp_prefixes if f not in set(seeds)})
        self.assertEqual(len(result.confirmations), new_frp_count)
        self.assertEqual(result.final_coverage, new_frp_count * (2 ** 72))

    def test_early_stop_saves_packets(self):
        # A failing parent costs exactly one packet under the learned order.
        world = _small_world(8, seed=9)
        prober = SyntheticProber(world, "icmp")
        parents = sorted({(s[0] & PREFIX_MASKS[52], 52) for s in world.seed_prefixes})
        store = collect_calibration(prober, parents, 9, cohort="icmp", parent_child_ratio=0.0)
        cfg = EngineConfig(run_seed=9, probe_type="icmp", budget=16, cohort="icmp",
                           deferral=False, min_match=3)
        parent = parents[0]
        # A single candidate = the failing parent; it should fail in < 16 packets.
        cands = type("C", (), {"prefix": parent})()
        result = MissFirstEngine(prober, [cands], store, cfg, CoverageUnion()).run()
        self.assertLess(result.rounds[0].packets_sent, 16)


class TestBaselines(unittest.TestCase):
    def test_full_round_baselines_run(self):
        world = _small_world(6, seed=11)
        prober = SyntheticProber(world, "icmp")
        roots = [(r.network_int, r.prefix_len) for r in world.roots]
        seeds = world.seed_prefixes
        cands = generate_candidates(roots, seeds, 11, 0.0)
        g = run_gungnir(prober, cands, 512, 11, CoverageUnion(seeds))
        l = run_luori(prober, cands, 512, 11, CoverageUnion(seeds))
        self.assertLessEqual(g.total_packets, 512)
        self.assertLessEqual(l.total_packets, 512)
        self.assertTrue(g.total_packets % 16 == 0)
        self.assertTrue(l.total_packets % 16 == 0)


class TestExperiment(unittest.TestCase):
    def test_end_to_end_missfirst_wins_or_ties(self):
        report = run_experiment(ExperimentConfig(n_roots=12, budget=4000, seed=42))
        methods = report["methods"]
        # At equal discovery budget MissFirst confirms at least as many FRPs as
        # the full-round baselines, and reaches its total at fewer packets.
        self.assertGreaterEqual(methods["MissFirst"]["events"], methods["Gungnir"]["events"])
        self.assertGreaterEqual(methods["MissFirst"]["events"], methods["Luori"]["events"])
        self.assertGreater(report["world"]["new_frp_count"], 0)
        self.assertEqual(report["world"]["new_frp_coverage"], methods["MissFirst"]["net_coverage"])


if __name__ == "__main__":
    unittest.main()
