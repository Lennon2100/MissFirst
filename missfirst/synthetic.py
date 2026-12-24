"""Three fixed binary word populations, each with marginal zero probability 1/4."""
from random import Random

from .config import WIDTH


def words(population, count, seed):
    rng = Random(seed)
    for _ in range(count):
        if population == "independent":
            # Two independent uniform words; one means a zero in the sample.
            yield rng.getrandbits(WIDTH) & rng.getrandbits(WIDTH)
        elif population == "correlated":
            # Half of the words have no zeros; the other half have fair bits.
            yield 0 if rng.getrandbits(1) else rng.getrandbits(WIDTH)
        elif population == "four_zeros":
            yield sum(1 << j for j in rng.sample(range(WIDTH), 4))
        else:
            raise ValueError(population)
