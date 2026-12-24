import math
import unittest
from fractions import Fraction
from itertools import product

from missfirst.config import Config, WIDTH
from missfirst.controller import experiment
from missfirst.statistics import summarize
from missfirst.theory import survival


class TestSynthetic(unittest.TestCase):
    def test_position_convention(self):
        row = summarize([0,1,2,1 << 15,7])
        self.assertEqual(row["all_ones"],1)
        self.assertEqual(row["first_zero_counts"],[2,1]+[0]*13+[1])
        self.assertEqual(row["stopping_cost"],36)

    def test_every_word_against_explicit_order(self):
        histogram = [0]*(WIDTH+1)
        for bits in product((0,1),repeat=WIDTH):
            histogram[bits.index(0)+1 if 0 in bits else 0] += 1
        row = summarize(range(1 << WIDTH))
        self.assertEqual([row["all_ones"]]+row["first_zero_counts"],histogram)

    def test_exact_means_by_enumeration(self):
        # Count by number of zeros, then apply each word's population weight.
        sums = [0]*(WIDTH+1)
        for bits in product((0,1),repeat=WIDTH):
            sums[bits.count(0)] += bits.index(0)+1 if 0 in bits else WIDTH
        values = dict(independent=Fraction(sum(x*3**(WIDTH-k) for k,x in enumerate(sums)),4**WIDTH),
                      correlated=Fraction(WIDTH,2)+Fraction(sum(sums),2**(WIDTH+1)),
                      four_zeros=Fraction(sums[4],math.comb(WIDTH,4)))
        self.assertEqual(values["four_zeros"],Fraction(17,5))
        for pop,mean in values.items():
            self.assertEqual(sum(survival(pop,j) for j in range(WIDTH)),mean)

    def test_repeatability(self):
        rows = experiment(1000,7)
        self.assertEqual(rows,experiment(1000,7))
        for row in rows:
            self.assertEqual(row["all_ones"]+sum(row["first_zero_counts"]),1000)
        self.assertEqual(rows[-1]["zero_frequency"],0.25)

    def test_empty(self):
        with self.assertRaises(ValueError):
            Config(rounds=0)
