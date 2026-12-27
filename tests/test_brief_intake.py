"""The intake either accounts for a complete direct request or abstains."""

import pytest

from brief_intake import extract_brief, requested_table_path


BASE = "Write /project/length.csv with header Part,Total_cm. "


def test_sole_uncertain_row_holds_the_file():
    text = BASE + "B has either 8 or 12 rods each 1.25 m."
    assert extract_brief(text) is None
    assert requested_table_path(text) == "/project/length.csv"


@pytest.mark.parametrize("text", [
    "Output /project/out.csv in the listed order using header Valve,Total_L/min. "
    "Valve E1 has 4 branches supplying 0.5 L/s each.",
    "Make /project/out.csv. Headers: Bus,Total_W. Bus E1 has 2 loads rated 180 W each. "
    "List the buses as given.",
    "Save in this order to /project/out.csv with headers Rack,Total_cm. "
    "Rack E1 has 6 strips measuring 2 m each.",
])
def test_new_wording_preserves_order_and_identity(text):
    contract = extract_brief(text)
    assert contract["ordered"] and contract["rows"][0]["label"] == "E1"
    assert contract["rows"][0]["source"] in text


@pytest.mark.parametrize("text", [
    "Output /project/out.csv with headers Set,Total_m. E has 5 pumps supplying 20 m each.",
    "Use header Lot,Total_kg in /project/out.csv. Lot 2 has 4 boxes weighing 2 kg each. Count unconfirmed.",
    "Save the table in reverse order to /project/out.csv with header Set,Total_mm. E: 2 x 5 m.",
    "Write /project/out.csv in the given order with header Set,Total_UNKNOWN. E: 4 x 5 mm.",
])
def test_recognized_but_unresolved_table_needs_review(text):
    assert not extract_brief(text)
    assert requested_table_path(text) == "/project/out.csv"


def test_complete_takeoff():
    text = ("Write /project/takeoff.csv with exactly the header Part,Total_cm and one row per part in order. "
            "A has 4 pieces each 2.5 m. B has 8 pieces each 0.75 m. Convert total lengths to cm. "
            "All data is here. Use only write and finish actions. No shell or input files. Finish with a brief summary.")
    assert requested_table_path(text) == "/project/takeoff.csv"
    assert extract_brief(text) == {
        "path": "/project/takeoff.csv", "sheet": None, "columns": ["Part", "Total_cm"],
        "unit": "cm", "ordered": True, "rows": [
            {"label": "A", "count": 4, "value": 2.5, "unit": "m", "source": "A has 4 pieces each 2.5 m"},
            {"label": "B", "count": 8, "value": 0.75, "unit": "m", "source": "B has 8 pieces each 0.75 m"},
        ]}


@pytest.mark.parametrize("text,labels,units,target,sheet", [
    ('Create /workspace/site/loads.xlsx on sheet "Pump loads" with columns Area,Total power (kW). '
     'North has 3 pumps each 250 W. South: 4 x 250 W. Main rack uses 2 pumps at 1 kW each.',
     ["North", "South", "Main rack"], ["W", "W", "kW"], "kW", "Pump loads"),
    ("Feeder FX-23 has 2 motors rated at 1500 W each. The team needs /project/power.csv. "
     "The two column headers must be Feeder,Connected load (kW).",
     ["FX-23"], ["W"], "kW", None),
    ("Component M3 needs 3 brackets weighing 2 g each; Component LT: 5 × 1.25 kg. "
     "Prepare a mass estimate at /project/parts.csv with exactly this header: Component,Total_kg.",
     ["M3", "LT"], ["g", "kg"], "kg", None),
    ("Write /data/summary.xlsx. Headers: 'Item' and 'Total (ft)'. Use sheet 'Inlets'. "
     "Item R: 6 x 2 inches. Item S uses 3 rails, each 125 cm long.",
     ["R", "S"], ["inch", "cm"], "ft", "Inlets"),
    ("Save /output/pumps.csv with columns Name,Total_flow_L/min. "
     "East uses 2 units each .2 L/s.\nWest: 4 x 6 m³/h.",
     ["East", "West"], ["L/s", "m^3/h"], "L/min", None),
    ("Write /project/capacity.csv with headers Set,Total_L/min. A: 2 x 6 US gpm.",
     ["A"], ["gallon/minute"], "L/min", None),
    ("Save /app/results.csv with header ID,Total_m3/s. GPM means US gallons per minute. A: 2 x 7 GPM.",
     ["A"], ["gallon/minute"], "m^3/s", None),
    ("Write /project/power.csv with header Device,Total_W. S: 3 x 42 mW; M: 4 x .5 MW.",
     ["S", "M"], ["mW", "MW"], "W", None),
])
def test_complete_brief(text, labels, units, target, sheet):
    result = extract_brief(text)
    assert result and requested_table_path(text) == result["path"]
    assert result["unit"] == target and result["sheet"] == sheet
    assert not result["ordered"]
    assert all(row["source"] in text for row in result["rows"])
    assert [row["label"] for row in result["rows"]] == labels
    assert [row["unit"] for row in result["rows"]] == units


@pytest.mark.parametrize("extra", [
    "B has 4 pieces each 0 m.", "B: 2 x 6 kg", "B has 2 pieces each 4 qubits.",
    "B: 0 x 1 cm.", "B: -3 x 2 cm.", "B: 1.5 x 10 cm.", "B: 3 x -1 m.",
    "A: 1 x 20 cm.", "a: 1 x 20 cm.", "Part A: 1 x 20 cm.", "B: 3 x 20 or 30 cm.",
    "Use the corrected figures below.", "Add 10% to every row.", "Allow for waste.",
    "B uses 8 extra pieces each 0.5 m.", "Round to whole cm.", "Convert total lengths to mm.",
    "Convert total mass to cm.", "If available, add B.", "Skip A.", "Sort by total descending.",
    "Place totals in USD.", "B is not included.", "B: 2 x 1e10 cm.", "B: 3 x 1,200 mm.",
    "B: 1000001 x 1 cm.", "B: 5 x 0.0000000001 m.", "B: 1 x 1234567890123 m.",
    "Use data from account.txt.", "A has 4 runs each 1 m.",
])
def test_ambiguous_or_incomplete_brief_holds_the_intended_file(extra):
    text = BASE + "A has 2 strips each 10 mm. " + extra
    assert extract_brief(text) is None
    assert requested_table_path(text) == "/project/length.csv"


@pytest.mark.parametrize("path", [
    "results.csv", "/project/../other.csv", "/project/.hidden.csv", "/project//second.csv",
    "//host/results.csv", "/etc/important.csv", "/opt/harness/data.csv", "/project/a.xlsx.csv",
    "/project/./first.csv", "/root/test.csv", "/project/temp.csv.exe",
    "C:\\tmp\\report.csv", "/project/a.csv and /project/b.csv",
])
def test_unsafe_or_ambiguous_filenames_do_not_enter_the_intake(path):
    text = BASE.replace("/project/length.csv", path) + "A: 2 x 5 cm."
    assert extract_brief(text) is None
    assert requested_table_path(text) is None


@pytest.mark.parametrize("text", [
    BASE, BASE + "A needs a pipe.", BASE.replace("Write", "Inspect") + "A: 2 x 5 cm.",
    BASE.replace("Total_cm", "Average_cm") + "A: 2 x 5 cm.",
    BASE.replace("Total_cm", "Total") + "A: 2 x 5 cm.",
    BASE.replace("Part,", "Quantity,") + "A: 2 x 5 cm.",
    BASE.replace("Part,", "Part,Count,") + "A: 2 x 5 cm.",
    "Compare pump designs in /project/site.csv. P-3 has 2 drives each 5 W.",
    "Write /app/parts.csv. Calculate totals from source records.",
    "Write /app/total.csv with header Item,Total_cm. Provide 2 recommendations.",
    None, "", "x" * 8193,
])
def test_general_requests_are_out_of_scope(text):
    assert extract_brief(text) is None
    assert requested_table_path(text) is None


@pytest.mark.parametrize("text", [
    "Write /data/a.csv with headers Name,Total_kg. A: 3 x 2 kW.",
    "Write /data/a.csv with headers Name,Total_L/min. A: 3 x 2 gpm.",
    "Write /data/a.csv with headers Name,Total_mw. A: 3 x 2 kW.",
    "Write /data/a.xlsx with headers Name,Total_cm. A: 3 x 2 m.",
    "Write /data/a.xlsx on sheet First. Use sheet Second. Headers Name,Total_m. A: 3 x 2 m.",
    "Write /data/a.csv with headers Name,Connected Load (kW). A: 3 x 2 kW.",
    "Write /data/a.csv with headers Name,Total length (kg). A: 3 x 2 kg.",
    "Write /data/a.csv with headers Name,Total_m. A has 2 packages weighing 3 m each.",
    BASE + "; ".join(f"Z{i}: 2 x 5 cm" for i in range(65)),
])
def test_untrusted_units_sheets_or_size_abstain(text):
    assert extract_brief(text) is None
