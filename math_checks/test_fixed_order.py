import unittest

from fixed_order import check


class FixedOrderTests(unittest.TestCase):
    def test_all_lengths(self):
        for n in range(1, 17):
            groups = check(n)
            self.assertEqual(sum(g["strings"] for g in groups), 2**n)
            self.assertEqual(groups[0]["mean"], str(n))
            self.assertEqual(groups[-1]["mean"], "1")

    def test_four_failures(self):
        group = check(16)[4]
        self.assertEqual(group["strings"], 1820)
        self.assertEqual(group["mean"], "17/5")
