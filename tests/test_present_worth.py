"""Synthetic end-of-year service windows with an independent rational oracle."""

from decimal import Decimal, FloatOperation, localcontext
from fractions import Fraction
import math

import pytest

from present_worth import uniform_series_factor


def test_deferred_payments_still_escalate_from_year_zero():
    assert uniform_series_factor(3.0, 5.0, 1, 0, 0) == 8 + 16 + 32
    assert uniform_series_factor(4, 4, 0, 1, 1) == 1 / 256
    assert uniform_series_factor(1, 200, 0, 0, 0) == 200.0
    assert uniform_series_factor(2, 200, -.25, -.5, .5) == 199.0


@pytest.mark.parametrize("growth,prices,discount", [
    (.125, -.25, .5), (math.nextafter(.125, 1), -.25, .5),
    (math.nextafter(.125, 0), -.25, .5), (0, 1e-16, -2e-16),
    (-.125, .125, -.375), (.25, -.25, -.5), (-.5, .5, .5),
])
def test_against_exact_terms_even_in_low_precision_caller(growth, prices, discount):
    ratio = (1 + Fraction(growth)) / ((1 + Fraction(prices)) * (1 + Fraction(discount)))
    exact = sum(ratio ** t for t in range(11, 201))
    with localcontext() as ctx:
        ctx.prec = 4
        ctx.traps[FloatOperation] = True
        result = uniform_series_factor(11, 200, growth, prices, discount)
    assert type(result) is float and result == float(exact)


def test_rates_adjacent_to_minus_one():
    low = math.nextafter(-1, 0)
    assert uniform_series_factor(1, 1, low, 0, 0) == 2.0 ** -53
    assert uniform_series_factor(1, 1, 0, low, 0) == 2.0 ** 53
    assert uniform_series_factor(200, 200, low, low, 0) == 1


@pytest.mark.parametrize("rate", [math.nan, math.inf, -math.inf, -1, 1.00001, -1.5,
                                   10**400, True, False, None, "0", Decimal(".1"), [0]])
def test_rates_must_be_unwrapped_and_bounded(rate):
    for i in range(3):
        rates = [0, 0, 0]
        rates[i] = rate
        with pytest.raises(ValueError):
            uniform_series_factor(1, 3, *rates)


@pytest.mark.parametrize("first,last", [(0, 1), (2, 1), (1, 201), (1.5, 2), (2, 2.5),
                                        (True, 1), (1, "2"), (None, 2), (math.nan, 1), (1, math.inf)])
def test_invalid_service_window(first, last):
    with pytest.raises(ValueError):
        uniform_series_factor(first, last, 0, 0, 0)


@pytest.mark.parametrize("growth,prices,discount", [
    (-.99, 1, 1), (-.89, 1, 1), (1, -.99, -.99),
])
def test_unrepresentable_factors(growth, prices, discount):
    with pytest.raises(ValueError, match="float range"):
        uniform_series_factor(200, 200, growth, prices, discount)
