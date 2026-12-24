from .config import SCENARIOS
from .statistics import summarize
from .synthetic import words
from .theory import exact


def experiment(rounds, seed):
    rows = []
    for index, population in enumerate(SCENARIOS):
        sample = summarize(words(population,rounds,seed+index))
        theory = exact(population,rounds)
        error = sample["sample_mean"]-theory["expected"]
        rows.append(dict(population=population, seed=seed+index, **sample,
                         **theory, error=error, z=error/theory["standard_error"]))
    return rows
