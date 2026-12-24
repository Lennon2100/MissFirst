"""Exact population statistics, independent of the Monte Carlo generator."""
from fractions import Fraction
from math import comb, sqrt

from .config import WIDTH


def survival(population, j):
    """Probability that the first j positions contain no zero."""
    if population == "independent":
        return Fraction(3,4)**j
    if population == "correlated":
        return (1 + Fraction(1,2)**j) / 2
    if population == "four_zeros":
        return Fraction(comb(WIDTH-j,4),comb(WIDTH,4))
    raise ValueError(population)


def exact(population, count):
    tails = [survival(population,j) for j in range(WIDTH)]
    mean = sum(tails)
    second = sum((2*j+1)*p for j,p in enumerate(tails))
    return dict(exact_mean=str(mean), expected=float(mean),
                standard_error=sqrt(float((second-mean**2)/count)),
                expected_all_ones=float(survival(population,WIDTH)))
