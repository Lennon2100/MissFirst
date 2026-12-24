"""Summarize fully generated words. Slot order is immutable."""
from .config import WIDTH


def summarize(words):
    # Index zero distinguishes all ones from a first zero at the last position.
    histogram = [0]*(WIDTH+1)
    zeros = 0
    for mask in words:
        histogram[(mask & -mask).bit_length()] += 1
        zeros += mask.bit_count()
    n = sum(histogram)
    if not n:
        raise ValueError("empty sample")
    total = WIDTH*histogram[0] + sum(i*c for i,c in enumerate(histogram))
    return dict(rounds=n, zero_frequency=zeros/(WIDTH*n), all_ones=histogram[0],
                first_zero_counts=histogram[1:], fixed_cost=n*WIDTH,
                stopping_cost=total, sample_mean=total/n)
