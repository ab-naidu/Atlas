"""Synthetic package requests, with no dependence on benchmark files."""

import re

import pytest

from archive_intake import extract_package


BRIEF = """Write the specified archive to `deliverables/panels.zip`.

Produce `deliverables/panels.zip` containing, for **each** of the two areas X in {WEST, EAST}:

1. `PANEL_X.dxf` — issued drawing
2. `DATA_X.xlsx` — the measured observation table
   (one row per interval, **at least 5 rows**, **covering the whole year**,
    every required column populated with a number).

Also include the following common files:
3. `register.csv` — columns `code, ref, note`
4. `readme.md` — project narrative

### `DATA_X.xlsx`

Three sheets. `Inputs` and `Summary` are two-column key/value sheets,
the key in column A and a **number** (or an allowed token) in column B.
`Samples` is a table with a header row and one row per interval.

| sheet | required keys / columns (units in the name) |
|---|---|
| `Inputs` | `k1`, `k2` |
| `Samples` | `Time`, `Load`, `kW` — at least 5 rows, every column numeric |
| `Summary` | `ControlMode` (**`fixed` or `variable`**), `k3` — consult `k1` and `kW`. |

### Other notes
Always deliver `deliverables/panels.zip`.
"""


def test_extracts_repeated_members_and_only_explicit_fields():
    result = extract_package(BRIEF)
    assert result["path"] == "deliverables/panels.zip"
    assert all(re.fullmatch(r"L\d+(-L\d+)?", r) for r in result["source_refs"])
    fields = ["Time", "Load", "kW"]
    sheets = [{"name": "Inputs", "required_keys": ["k1", "k2"], "numeric_keys": ["k1", "k2"]},
              {"name": "Samples", "columns": fields, "numeric_columns": fields, "min_data_rows": 5},
              {"name": "Summary", "required_keys": ["ControlMode", "k3"], "numeric_keys": ["k3"],
               "token_choices": {"ControlMode": ["fixed", "variable"]}}]
    assert result["members"] == [
        {"member": "PANEL_WEST.dxf"}, {"member": "DATA_WEST.xlsx", "sheets": sheets},
        {"member": "PANEL_EAST.dxf"}, {"member": "DATA_EAST.xlsx", "sheets": sheets},
        {"member": "register.csv", "columns": ["code", "ref", "note"]}, {"member": "readme.md"}]
    assert result["members"][1]["sheets"] is not result["members"][3]["sheets"]


def test_untyped_keys_and_examples_do_not_impose_value_types():
    text = BRIEF.replace("a **number** (or an allowed token)", "a value")
    text = text.replace("**`fixed` or `variable`**", "for example, `fast` or `off`")
    summary = extract_package(text)["members"][1]["sheets"][2]
    assert summary == {"name": "Summary", "required_keys": ["ControlMode", "k3"]}


def test_linked_field_is_not_a_third_token():
    text = BRIEF.replace("or an allowed token", "or, where specified, a listed token")
    text = text.replace("variable`**", "variable`**, and it must match `selector`")
    summary = extract_package(text)["members"][1]["sheets"][2]
    assert summary["token_choices"] == {"ControlMode": ["fixed", "variable"]}
    assert summary["numeric_keys"] == ["k3"]


@pytest.mark.parametrize("separator", [" — ", " – ", " - "])
def test_separator_notes_and_extra_code_spans_do_not_become_fields(separator):
    text = BRIEF.replace(" — ", separator).replace("every column numeric", "every column numeric, including `Load`")
    result = extract_package(text.replace("for **each**", "\n   for **each**"))
    assert result["members"][1]["sheets"][2]["required_keys"] == ["ControlMode", "k3"]


def test_multiline_named_description_applies_only_to_table():
    text = BRIEF.replace(" — at least 5 rows, every column numeric", "")
    text = text.replace("every required column", "every one of these columns")
    table = extract_package(text)["members"][1]["sheets"][1]
    assert table["min_data_rows"] == 5 and table["numeric_columns"] == table["columns"]


def test_no_unstated_units_or_minimums():
    text = BRIEF.replace(" — at least 5 rows, every column numeric", "")
    text = text.replace("**at least 5 rows**, ", "").replace("every required column populated with a number", "")
    table = extract_package(text)["members"][1]["sheets"][1]
    assert table == {"name": "Samples", "columns": ["Time", "Load", "kW"]}


@pytest.mark.parametrize("old,new", [
    ("WEST, EAST", "WEST, west"), ("WEST, EAST", "WEST, ../../secret"), ("WEST, EAST", ""),
    ("PANEL_X.dxf", "../PANEL_X.dxf"), ("PANEL_X.dxf", "DATA_X.xlsx"),
    ("PANEL_X.dxf", "other.zip/../PANEL_X.dxf"), ("register.csv", "PANEL_WEST.dxf"),
    ("at least 5 rows, every column", "at least 3 rows, every column"),
    ("`k1`, `k2`", "`k1`, `K1`"), ("### `DATA_X.xlsx`", "### `Different.xlsx`"),
    ("two-column key/value sheets", "unidentified sheets"),
    ("| `Inputs`", "| `Other`"), ("|---|---|", ""), ("| `Summary`", "| `Samples`"),
    ("key in column A", "key in column B"), ("table with a header row", "plain narrative"),
    ("Produce", "Do not produce"), ("Produce", "Consider an example"),
])
def test_malformed_ambiguous_and_unsafe_data_abstain(old, new):
    assert extract_package(BRIEF.replace(old, new)) is None


@pytest.mark.parametrize("text", [None, {}, [], "", "x" * 80001, BRIEF + BRIEF,
                                   "Inspect the three files and give me an answer."])
def test_unrecognized_input_abstains(text):
    assert extract_package(text) is None
