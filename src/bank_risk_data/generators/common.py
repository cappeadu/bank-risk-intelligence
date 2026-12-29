"""Small deterministic helpers shared by dataset generators."""

import calendar
from datetime import date
from typing import Hashable

import numpy as np


def allocate_counts(total: int, weights: dict[Hashable, float]) -> dict[Hashable, int]:
    """Turn category shares into whole-number counts using largest remainders."""
    if total < 0:
        raise ValueError("total cannot be negative")
    if not weights or any(weight < 0 for weight in weights.values()):
        raise ValueError("weights must be a non-empty mapping of non-negative values")
    weight_total = sum(weights.values())
    if weight_total <= 0:
        raise ValueError("at least one weight must be greater than zero")

    exact_counts = {
        key: total * weight / weight_total for key, weight in weights.items()
    }
    counts = {key: int(value) for key, value in exact_counts.items()}
    remaining = total - sum(counts.values())
    order = sorted(
        weights,
        key=lambda key: exact_counts[key] - counts[key],
        reverse=True,
    )
    for key in order[:remaining]:
        counts[key] += 1
    return counts


def sample_categories(
    total: int, weights: dict[Hashable, float], rng: np.random.Generator
) -> list[Hashable]:
    """Sample categories with exact apportioned counts, then shuffle the rows."""
    counts = allocate_counts(total, weights)
    values = [category for category, count in counts.items() for _ in range(count)]
    rng.shuffle(values)
    return values


def choose_weighted_indices(
    candidates: list[int], weights: np.ndarray, count: int, rng: np.random.Generator
) -> list[int]:
    """Select candidate indices without replacement using positive weights."""
    if count < 0 or count > len(candidates):
        raise ValueError("selection count must fit the candidate pool")
    if count == 0:
        return []
    weights = np.asarray(weights, dtype=float)
    if len(weights) != len(candidates) or np.any(weights < 0) or weights.sum() <= 0:
        raise ValueError("selection weights must be non-negative and match candidates")
    probabilities = weights / weights.sum()
    selected = rng.choice(candidates, size=count, replace=False, p=probabilities)
    return [int(index) for index in np.atleast_1d(selected)]


def age_on(date_of_birth: date, reference_date: date) -> int:
    """Calculate completed years of age on a given date."""
    return (
        reference_date.year
        - date_of_birth.year
        - (
            (reference_date.month, reference_date.day)
            < (date_of_birth.month, date_of_birth.day)
        )
    )


def add_months_clamped(start_date: date, months: int) -> date:
    """Add calendar months, using the final day when a month is shorter."""
    month_index = start_date.year * 12 + (start_date.month - 1) + months
    year, zero_based_month = divmod(month_index, 12)
    month = zero_based_month + 1
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def add_years_clamped(start_date: date, years: int) -> date:
    """Add calendar years and clamp leap-day birthdays to the month's last day."""
    year = start_date.year + years
    day = min(start_date.day, calendar.monthrange(year, start_date.month)[1])
    return date(year, start_date.month, day)


def uniform_date(start_date: date, end_date: date, rng: np.random.Generator) -> date:
    """Return a uniformly sampled calendar day, including both endpoints."""
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date")
    ordinal = int(rng.integers(start_date.toordinal(), end_date.toordinal() + 1))
    return date.fromordinal(ordinal)
