"""Bounded present-worth factors for a base-date price paid at year ends."""

from decimal import Context, Decimal, localcontext
import math
import sys


def uniform_series_factor(first_year, last_year, nominal_growth, inflation, real_discount) -> float:
    """Sum escalated, discounted unit payments over an inclusive service window.

    Rates are fractions. The first payment is escalated and discounted from year
    zero, including all deferred years. Only unwrapped Python ints and floats
    are accepted. The result must be a positive, normal, finite float.
    """
    for year in (first_year, last_year):
        if type(year) not in (int, float) or not 1 <= year <= 200 or int(year) != year:
            raise ValueError("Service years must be integers from 1 through 200")
    if first_year > last_year:
        raise ValueError("Service must end on or after the first year")
    rates = nominal_growth, inflation, real_discount
    if any(type(rate) not in (int, float) or not -1 < rate <= 1 for rate in rates):
        raise ValueError("Each rate must be a finite fraction greater than -1 and at most 1")

    # Decimal(float) preserves the distance to -1 even for adjacent binary
    # floats. Summing at most 200 positive terms avoids subtracting near-equal
    # powers or dividing by a tiny spread when the net ratio is close to one.
    with localcontext(Context(prec=80)):
        growth, prices, discount = (1 + Decimal(rate) for rate in rates)
        ratio = growth / (prices * discount)
        term = total = ratio ** int(first_year)
        for _ in range(int(last_year) - int(first_year)):
            term *= ratio
            total += term
        result = float(total)
    if not math.isfinite(result) or result < sys.float_info.min:
        raise ValueError("Present-worth factor overflows or underflows the normal float range")
    return result
