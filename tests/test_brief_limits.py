"""Check synthetic permit revisions without external evidence."""

from copy import deepcopy
from itertools import permutations

import pytest

from brief_limits import ground_ranking
from feasible_options import rank_options


CAP = "Current permit: West withdrawal <= 9,000 gal/year."
FLOOR = "Revised permit: West flow >= 2.5 m^3/day."
OLD = "Superseded permit: West withdrawal <= 12,000 gal/year."
OTHER = "Current permit: East withdrawal <= 9,000 gal/year."


def action():
    return {
        "tool": "rank_options", "objective": "cost", "direction": "min", "source": "Brief section 1",
        "constraints": [
            {"name": "withdrawal", "op": "<=", "bound": 9000, "unit": "gal/year", "source": CAP},
            {"name": "flow", "op": ">=", "bound": 2.5, "unit": "m^3/day", "source": FLOOR},
        ],
        "options": [
            {"id": "Low cost", "values": {"cost": 7, "withdrawal": 9500, "flow": 3}},
            {"id": "Low water", "values": {"cost": 9, "withdrawal": 9000, "flow": 2.5}},
        ],
    }


def test_reordering_assets_history_and_conditions_preserves_selection_and_line_evidence():
    expected = None
    for rows in permutations((CAP, FLOOR, OLD, OTHER)):
        for reverse in (False, True):
            data = action()
            if reverse:
                data["constraints"].reverse()
            original = deepcopy(data)
            brief = "Select the cheapest design under the West permit.\r\n\r\n" + "\r\n".join(rows)
            ranking, evidence = ground_ranking(brief, data, "West")
            assert data == original
            assert evidence == [
                {"name": "flow", "op": ">=", "unit": "m^3/day", "line": rows.index(FLOOR) + 3},
                {"name": "withdrawal", "op": "<=", "unit": "gal/year", "line": rows.index(CAP) + 3},
            ]
            assert rank_options(ranking)["selected"] == "Low water"
            expected = expected or ranking
            assert ranking == expected


def test_unqualified_clauses_are_valid_only_when_unambiguous():
    data = action()
    cap = "West withdrawal <= 9000 gal/year"
    data["constraints"][0]["source"] = cap
    assert ground_ranking(cap + "\n" + FLOOR, data, "West")[1][1]["line"] == 1
    for extra in (CAP, cap, OLD.replace("Superseded", "Original")):
        with pytest.raises(ValueError):
            ground_ranking("\n".join([cap, FLOOR, extra]), data, "West")


def test_original_needs_an_explicit_replacement_and_two_sided_limits_must_share_units():
    data = action()
    original = OLD.replace("Superseded", "Original")
    text = "\n".join([original, CAP, FLOOR])
    assert ground_ranking(text, data, "West")[1][1]["line"] == 2
    for unit in ("m^3/day", "m^3/year"):
        limit = f"West flow <= 9 {unit}."
        rule = dict(data["constraints"][1], op="<=", bound=9, unit=unit, source=limit)
        expanded = {**data, "constraints": data["constraints"] + [rule]}
        if unit == "m^3/day":
            assert len(ground_ranking(text + "\n" + limit, expanded, "West")[1]) == 3
        else:
            with pytest.raises(ValueError):
                ground_ranking(text + "\n" + limit, expanded, "West")


@pytest.mark.parametrize("change", [
    {"source": OLD, "bound": 12000}, {"source": OTHER}, {"source": "9,000 gal/year"},
    {"unit": "gal/day"}, {"unit": "kgal/year"}, {"unit": "Gal/year"}, {"bound": 8999.999999},
    {"bound": True}, {"bound": float("inf")}, {"op": ">="}, {"name": "flow"}, {"extra": True},
])
def test_reject_stale_inexact_or_wrong_asset_citations(change):
    data = action()
    data["constraints"][0].update(change)
    with pytest.raises(ValueError):
        ground_ranking("\n".join([CAP, FLOOR, OTHER, OLD]), data, "West")


@pytest.mark.parametrize("extra", [
    "West peak <= 100 gal/day.", "West withdrawal <= 100 gal/year.",
    "Revised permit: West withdrawal <= 12,000 gal/year.",
    "west peak <= 10 gal/day.", "West flow >= 2L/min if needed.",
    "2024-01-01 permit: West flow >= 0.3 m^3/day.",
])
def test_unmapped_or_ambiguous_limits_fail_closed(extra):
    with pytest.raises(ValueError):
        ground_ranking("\n".join([CAP, FLOOR, extra]), action(), "West")


@pytest.mark.parametrize("template", [
    "Example:\n{}", "If approved:\n{}", "Unless stated otherwise:\n{}", "~~~\n{}\n~~~",
    "```text\n{}\n```", "> {}", '"{}"', "    {}", "If approved, {}", "{} if permitted.",
    "Optional:\n\n{}", "Superseded permit:\n{}", "For instance,\n{}",
    "Prior permit:\n{}", "Do not use these limits:\n{}", "Provided that funding is approved:\n{}",
])
def test_context_never_promotes_an_example_to_a_requirement(template):
    with pytest.raises(ValueError):
        ground_ranking(template.format(CAP) + "\n" + FLOOR, action(), "West")


@pytest.mark.parametrize("amount", ["9,00", "09,0,00", "9e3", "9000.000000000001", "9 000"])
def test_numeric_tokens_and_decimal_precision(amount):
    data = action()
    raw = CAP.replace("9,000", amount)
    data["constraints"][0]["source"] = raw
    with pytest.raises(ValueError):
        ground_ranking(raw + "\n" + FLOOR, data, "West")


def test_incomplete_duplicate_and_invalid_specs():
    data = action()
    rules = data["constraints"]
    for invalid in (None, {}, *({**data, "constraints": rows} for rows in
                                 ([], rules[:1], rules * 2, [None], [rules[0], {}]))):
        with pytest.raises(ValueError):
            ground_ranking(CAP + "\n" + FLOOR, invalid, "West")
    for brief in (None, "", "\x00", "x" * 80001, "\n" * 3001, "x" * 4097):
        with pytest.raises(ValueError):
            ground_ranking(brief, data, "West")
    for asset in (None, "", "West ", "west", "East", "West|East"):
        with pytest.raises(ValueError):
            ground_ranking(CAP + "\n" + FLOOR, data, asset)
