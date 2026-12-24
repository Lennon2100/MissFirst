import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from catalog import compare, prefix, summarize, overlap


class CatalogTest(unittest.TestCase):
    def test_containment_and_aliases(self):
        with TemporaryDirectory() as d:
            a, b = Path(d)/"a", Path(d)/"b"
            a.write_text("# header\n2001:db8::/124\n2001:0db8::1/124\n2001:db8::/125\n")
            b.write_text("2001:db8::/125\n2001:db8::10/124\n")
            result = compare(a,b)
            self.assertEqual(result["a"]["rows"], 3)
            self.assertEqual(result["a"]["distinct"], 2)
            self.assertEqual(result["a"]["outer"], 1)
            self.assertEqual(result["overlap"], dict(common_cidrs=1, shared_addresses=8,
                                                     only_a=8, only_b=16, address_jaccard=0.25))

    def test_limits(self):
        self.assertIsNone(overlap(set(), set(), 0, 0)["address_jaccard"])
        self.assertEqual(summarize({prefix("::/0"), prefix("::1/128")})["addresses"], 2**128)

    def test_different_lengths(self):
        a = {prefix("2001:db8::/48")}
        b = {prefix("2001:db8::/49"), prefix("2001:db8:0:8000::/49")}
        result = overlap(a,b,2**80,2**80)
        self.assertEqual(result["common_cidrs"], 0)
        self.assertEqual(result["address_jaccard"], 1)
