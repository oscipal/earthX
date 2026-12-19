"""Classes of a measure: quantiles, natural breaks, equal intervals (A21b, plan §6.1, F6)."""

from __future__ import annotations

import itertools
import random

import pytest

from earthx.processing.table_classes import JENKS_EXACT, METHODS, classify, rounded_bounds


def test_quantiles_give_five_classes_of_about_the_same_size() -> None:
    result = classify(range(1, 101))
    assert result.method == "quantile" and len(result.counts) == 5 and result.exact and not result.diverging
    assert result.counts == (20, 20, 20, 20, 20)
    assert result.bounds[0] == 1 and result.bounds[-1] == 100
    assert result.inner == pytest.approx((20.8, 40.6, 60.4, 80.2))


def test_equal_intervals_divide_the_range_evenly() -> None:
    result = classify(range(0, 101, 5), "equal")
    assert result.bounds == (0.0, 20.0, 40.0, 60.0, 80.0, 100.0)
    assert result.counts == (4, 4, 4, 4, 5)  # a value on a break is in the upper class, the last class is closed


def test_natural_breaks_lie_in_the_gaps() -> None:
    clusters = [1, 2, 3, 10, 11, 12, 50, 51, 52, 100, 101, 200, 201]
    result = classify(clusters, "natural")
    assert result.inner == (10.0, 50.0, 100.0, 200.0) and result.counts == (3, 3, 3, 2, 2)


def _variance(groups: list[list[float]]) -> float:
    total = 0.0
    for group in groups:
        mean = sum(group) / len(group)
        total += sum((value - mean) ** 2 for value in group)
    return total


@pytest.mark.parametrize("seed", range(6))
def test_natural_breaks_are_the_optimal_partition(seed: int) -> None:
    rng = random.Random(seed)
    values = sorted(rng.sample(range(1, 200), 9))
    classes = 3
    best = min(
        _variance([values[a:b] for a, b in zip((0, *cuts), (*cuts, len(values)), strict=True)])
        for cuts in itertools.combinations(range(1, len(values)), classes - 1)
    )
    result = classify(values, "natural", classes)
    groups: list[list[float]] = [[] for _ in result.counts]
    for value in values:
        groups[result.index(value)].append(value)
    assert _variance(groups) == pytest.approx(best)


def test_natural_breaks_of_many_values_are_flagged_as_approximate() -> None:
    values = [float(i) * 1.37 for i in range(JENKS_EXACT + 500)]
    result = classify(values, "natural")
    assert not result.exact and len(result.counts) == 5 and sum(result.counts) == len(values)
    assert all(count > 0 for count in result.counts)
    assert classify(values, "quantile").exact


def test_few_distinct_values_get_one_class_per_value() -> None:
    result = classify([1, 1, 2, 2, 3])
    assert (result.bounds, result.counts) == ((1.0, 2.0, 3.0, 3.0), (2, 2, 1))
    assert [result.index(v) for v in (1, 2, 3)] == [0, 1, 2]
    same = classify([5, 5, 5])
    assert (same.bounds, same.counts) == ((5.0, 5.0), (3,))
    assert classify([4.0]).counts == (1,)


def test_ties_across_a_quantile_break_do_not_leave_an_empty_class() -> None:
    values = [0] * 50 + list(range(1, 21))
    result = classify(values)
    assert all(count > 0 for count in result.counts) and sum(result.counts) == 70


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("classes", [4, 5])
def test_a_diverging_measure_gets_classes_symmetric_around_zero(method: str, classes: int) -> None:
    values = [float(v) for v in range(-30, 31)] + [-5.5, 5.5, 12.25, -12.25]
    result = classify(values, method, classes)
    assert result.diverging and len(result.counts) == classes
    assert result.inner == tuple(-v for v in reversed(result.inner))
    # an even number of classes has a break at 0, an odd number a middle class around it
    assert (0.0 in result.inner) == (classes % 2 == 0)
    assert result.index(-1) == result.index(1) if classes % 2 else result.index(-1) < result.index(1)


def test_only_positive_values_or_zeros_are_not_diverging() -> None:
    assert not classify([0, 1, 2, 3, 4, 5, 6, 7]).diverging
    assert not classify([-3, -2, -1, 0, -4, -5, -6]).diverging
    assert classify([-3, 3, 4, -4, 1, -1, 2, -2]).diverging
    assert not classify(range(1, 30), diverging=False).diverging


def test_the_class_of_a_value_on_a_break_is_the_upper_one_and_outside_the_nearest() -> None:
    result = classify(range(0, 101, 5), "equal")
    assert [result.index(v) for v in (0, 19.99, 20, 99, 100)] == [0, 0, 1, 4, 4]
    assert result.index(-50) == 0 and result.index(1000) == 4


def test_rounded_bounds_use_two_significant_digits_of_the_range() -> None:
    assert rounded_bounds((0.0, 2512.3, 5033.7, 7512.9, 10000.0, 12345.0)) == (0.0, 3000.0, 5000.0, 8000.0, 10000.0, 13000.0)
    assert rounded_bounds((0.0, 1.0001, 1.0002, 1.0003, 2.0)) == (0.0, 1.0001, 1.0002, 1.0003, 2.0)
    assert rounded_bounds((3.0, 3.0)) == (3.0, 3.0)
    assert rounded_bounds((1.0, 2.0)) == (1.0, 2.0)


def test_the_assignment_does_not_use_the_rounded_bounds() -> None:
    result = classify(range(1, 101))  # the first break is 20.8
    assert rounded_bounds(result.bounds)[1] == 21.0
    assert result.index(20.9) == 1  # by the exact break 20.8, not by a rounded one
    assert result.bounds[1] == pytest.approx(20.8)


@pytest.mark.parametrize(
    ("values", "method", "classes"),
    [([], "quantile", 5), ([1.0, float("nan")], "quantile", 5), ([1.0, float("inf")], "equal", 5), ([1, 2, 3], "median", 5), ([1, 2], "equal", 1)],
)
def test_wrong_input_is_refused(values: list[float], method: str, classes: int) -> None:
    with pytest.raises(ValueError, match="values|method|classes"):
        classify(values, method, classes)
