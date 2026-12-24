import unittest
from ipaddress import IPv6Address

from missfirst.bsv.index import CounterexampleIndex, _first_diff_bit
from missfirst.bsv.prefixes import (
    child_prefix,
    format_prefix,
    parse_address,
    parse_prefix,
    sample_address,
    sample_count,
)
from missfirst.bsv.sampling import presample, stable_seed
from missfirst.bsv.coverage import CoverageUnion, interval, union_size
from missfirst.bsv.world import build_world


class TestPrefixes(unittest.TestCase):
    def test_roundtrip(self):
        p = parse_prefix("2001:db8::/48")
        self.assertEqual(format_prefix(*p), "2001:db8::/48")

    def test_child_and_group(self):
        parent = parse_prefix("2001:db8::/48")
        self.assertEqual(child_prefix(parent, 12), parse_prefix("2001:db8:0:c000::/52"))
        # slot 12 (1100) is group D, slot in group 0
        from missfirst.bsv.prefixes import group_name, slot_in_group
        self.assertEqual(group_name(12), "D")
        self.assertEqual(slot_in_group(12), 0)

    def test_sample_is_stratified(self):
        net, length = parse_prefix("2001:db8::/48")
        for slot in range(16):
            addr = parse_address(sample_address(net, length, slot))
            self.assertEqual((addr >> (128 - 52)) & 0xF, slot)

    def test_sample_count(self):
        self.assertEqual(sample_count(124), 16)
        self.assertEqual(sample_count(126), 4)
        self.assertEqual(sample_count(128), 1)


class TestSampling(unittest.TestCase):
    def test_deterministic_across_calls(self):
        net, length = parse_prefix("2001:db8::/48")
        a = presample(net, length, 1, "icmp", 0)
        b = presample(net, length, 1, "icmp", 0)
        self.assertEqual(a, b)
        c = presample(net, length, 1, "icmp", 1)
        self.assertNotEqual(a, c)

    def test_stable_seed_independent_of_hash_salt(self):
        self.assertEqual(stable_seed("a", 1, 2), stable_seed("a", 1, 2))
        self.assertNotEqual(stable_seed("a", 1, 2), stable_seed("a", 1, 3))


class TestCoverage(unittest.TestCase):
    def test_union_size(self):
        self.assertEqual(union_size([parse_prefix("2001:db8::/48")]), 2**80)

    def test_interval(self):
        self.assertEqual(interval(parse_prefix("::/0")), (0, 2**128))

    def test_marginal(self):
        u = CoverageUnion([parse_prefix("2001:db8::/49")])
        full = parse_prefix("2001:db8::/48")
        self.assertEqual(u.marginal(full), 2**79)
        u.add(full)
        self.assertEqual(u.marginal(full), 0)
        self.assertEqual(u.size(), 2**80)

    def test_add_returns_extension_flag(self):
        u = CoverageUnion()
        self.assertTrue(u.add(parse_prefix("2001:db8::/49")))
        self.assertTrue(u.add(parse_prefix("2001:db8:0:8000::/49")))
        self.assertFalse(u.add(parse_prefix("2001:db8::/50")))


class TestIndex(unittest.TestCase):
    def _ref_query(self, entries, network_int, prefix_len):
        out = []
        mask = ((1 << prefix_len) - 1) << (128 - prefix_len)
        for addr, ev in entries:
            if (addr & mask) == (network_int & mask):
                out.append(ev)
        return out

    def test_against_bruteforce(self):
        import random
        rng = random.Random(7)
        entries = [(rng.getrandbits(128), i) for i in range(200)]
        idx = CounterexampleIndex()
        for addr, ev in entries:
            idx.insert(addr, ev)
        for _ in range(100):
            net = rng.getrandbits(128)
            length = rng.randint(0, 128)
            mask = ((1 << length) - 1) << (128 - length) if length else 0
            net &= mask
            self.assertEqual(
                sorted(idx.query(net, length)),
                sorted(self._ref_query(entries, net, length)),
            )

    def test_duplicate_insert(self):
        idx = CounterexampleIndex()
        idx.insert(5, "a")
        idx.insert(5, "b")
        self.assertEqual(sorted(idx.query(5, 128)), ["a", "b"])

    def test_first_diff_bit(self):
        # _first_diff_bit indexes from the MSB of a 128-bit value.
        self.assertEqual(_first_diff_bit(1 << 127, 0), 0)
        self.assertEqual(_first_diff_bit(1 << 126, 0), 1)
        self.assertEqual(_first_diff_bit((1 << 127) | 1, (1 << 127) | 3), 126)


class TestWorld(unittest.TestCase):
    def test_frp_and_trap(self):
        world = build_world(n_roots=8, seed=1, child_frp_count=3, seed_child_count=1)
        self.assertEqual(len(world.roots), 8)
        self.assertTrue(world.frp_prefixes)
        self.assertTrue(world.seed_prefixes)
        self.assertTrue(world.traps)
        # Every planted FRP prefix is fully responsive: sample every stratum.
        for net, length in world.frp_prefixes:
            if length <= 124:
                for slot in range(16):
                    addr = sample_address(net, length, slot)
                    self.assertTrue(world.probe(addr), f"{format_prefix(net,length)} slot {slot}")
        # Seeds are a subset of the FRPs.
        self.assertTrue(set(world.seed_prefixes) <= set(world.frp_prefixes))
        # Traps at rate 0.0 never respond.
        for (net, length), rate in world.traps:
            self.assertEqual(rate, 0.0)
            addr = sample_address(net, length, 0)
            self.assertFalse(world.probe(addr))

    def test_contains_frp(self):
        world = build_world(n_roots=4, seed=2)
        for net, length in world.frp_prefixes:
            self.assertTrue(world.contains_frp((net, length)))


if __name__ == "__main__":
    unittest.main()
