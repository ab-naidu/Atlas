"""Synthetic equipment choices with explicit, independently checkable limits."""

from copy import deepcopy
import json
import sys

import pytest

from feasible_options import rank_options


def pump(key, price, flow, noise):
    return {"id": key, "values": {"cost_usd": price, "flow_lps": flow, "noise_dba": noise}}


@pytest.fixture
def contract():
    return {
        "tool": "rank_options", "source": "Procurement criteria 3.1",
        "objective": "cost_usd", "direction": "min",
        "constraints": [
            {"name": "flow_lps", "op": ">=", "bound": 8, "source": "Duty schedule 4"},
            {"name": "noise_dba", "op": "<=", "bound": 65, "source": "Acoustic spec 2"},
        ],
        "options": [
            pump("Small", 200, 7, 60), pump("Standard", 500, 8, 62),
            pump("Large", 600, 10, 65), pump("Loud", 100, 6, 70),
            pump("Unrated", 50, None, 60),
        ],
    }


def test_feasibility_precedes_cost_and_margins_are_traceable(contract):
    original = deepcopy(contract)
    result = rank_options(contract)
    assert original == contract
    assert result["decision"] == "selected" and result["selected"] == "Standard"
    assert result["objective_value"] == 500 and result["source"] == contract["source"]
    assert (result["feasible"], result["infeasible"], result["incomplete"]) == (2, 2, 1)
    assert result["margins"] == [
        {**contract["constraints"][0], "value": 8, "margin": 0},
        {**contract["constraints"][1], "value": 62, "margin": 3},
    ]
    small, loud = result["near_misses"]
    assert small["id"] == "Small" and small["violations"][0]["margin"] == -1
    assert loud["violation_count"] == 2 and loud["violations"][1]["margin"] == -5
    assert result["incomplete_examples"] == [{"id": "Unrated", "missing_or_invalid": ["flow_lps"]}]


def test_max_savings_with_two_sided_band_and_no_tie_breaker(contract):
    contract.update(objective="savings_usd", direction="max")
    contract["constraints"].append({"name": "flow_lps", "op": "<=", "bound": 10, "source": "Pipe limit"})
    for row, savings in zip(contract["options"], [900, 300, 400, 800, 700]):
        row["values"]["savings_usd"] = savings
    assert rank_options(contract)["selected"] == "Large"
    contract["options"][1]["values"]["savings_usd"] = 400
    contract["options"].reverse()
    result = rank_options(contract)
    assert result["decision"] == "tie" and result["selected"] is None
    assert result["tied"] == ["Large", "Standard"] and result["objective_value"] == 400


@pytest.mark.parametrize("value", [None, "8", True, float("nan"), float("inf"), -float("inf")])
def test_missing_or_invalid_data_never_wins(contract, value):
    contract["options"] = [pump("Bad", value, 9, 60), {"id": "No data"}, pump("Over", 50, 9, 66)]
    result = rank_options(contract)
    assert result["decision"] == "no_feasible"
    assert result["objective_value"] is result["selected"] is None
    assert result["incomplete"] == 2 and result["infeasible"] == 1
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("change", [
    {"direction": "asc"}, {"source": " "}, {"constraints": []}, {"options": []},
    {"options": [pump("A", 2, 9, 65), pump("a", 3, 8, 64)]},
    {"options": [pump(str(i), 1, 1, 1) for i in range(257)]},
    {"unrequested": True},
])
def test_reject_invalid_contract(contract, change):
    with pytest.raises(ValueError):
        rank_options({**contract, **change})


@pytest.mark.parametrize("change", [
    {"bound": False}, {"bound": float("nan")}, {"source": ""}, {"op": "<"},
    {"name": "flow_lps", "op": ">="}, {"name": "flow_lps", "bound": 7},
])
def test_invalid_duplicate_and_conflicting_constraints(contract, change):
    contract["constraints"][1].update(change)
    with pytest.raises(ValueError):
        rank_options(contract)


def test_large_mixed_numbers_and_overflow_safe_margins(contract):
    contract["options"] = [pump("One", 1, sys.float_info.max, 2**53 + 1)]
    contract["constraints"][0]["bound"] = -sys.float_info.max
    contract["constraints"][1]["bound"] = float(2**53)
    result = rank_options(contract)
    assert result["near_misses"][0]["violations"][0]["margin"] == -1
    contract["options"][0]["values"]["noise_dba"] = 1
    json.dumps(rank_options(contract), allow_nan=False)


def test_bounded_tie_report(contract):
    contract["options"] = [pump(str(i), 10, 8, 65) for i in range(256)]
    result = rank_options(contract)
    assert result["tie_count"] == 256 and len(result["tied"]) == 8
    assert result["selected"] is None
