"""Synthetic workspace checks. Original documents never become an editable plan."""

from copy import deepcopy
import json

import pytest

from deploy.workspace_checks import evaluate


BRIEF = ("Check the pipe schedule for unit errors. The total length must not exceed 25 m. "
         "Propose corrections and verify them.")


def table(header, rows, name="pipe.csv", sheet="CSV"):
    return {"name": name, "kind": "csv", "warnings": [], "summary": "", "excerpts": [],
            "tables": [{"sheet": sheet, "columns": header.split(","), "rows": rows}]}


def schedule():
    return table("section,length_m,count,total_cm", [["P-01", "2.5", "4", "1000"], ["P-02", "1.8", "3", "54"]])


def test_pipe_schedule_repaired_copy_and_independent_project_limit():
    doc = schedule()
    snapshot = deepcopy(doc)
    result = evaluate(BRIEF, [doc])
    assert doc == snapshot and result["issues"] == []
    assert len(result["requirements"]) == 2
    first, second, cap = result["checks"]
    assert first["row"] == 2 and first["status"] == "pass"
    assert second["label"] == "P-02" and second["residual"] == -486 and second["status"] == "mismatch"
    assert cap["row"] == 0 and cap["observed"] == 15.4 and cap["expected"] == 25
    assert cap["status"] == "pass" and "15.4 m" in result["totals"][0]
    assert result["repairs"] == [dict(file="pipe.csv", sheet="CSV", row=3, column="total_cm",
                                     before=54, after=540, unit="cm", verified=True)]
    snapshot["tables"][0]["rows"][1][-1] = str(result["repairs"][0]["after"])
    fixed = evaluate(BRIEF, [snapshot])
    assert not fixed["repairs"] and all(c["status"] == "pass" for c in fixed["checks"])
    json.dumps(result, allow_nan=False)


def test_correcting_a_total_does_not_change_infeasible_design():
    doc = schedule()
    brief = "The total length must not exceed 12 m."
    result = evaluate(brief, [doc])
    # The saved values sum to 10.54 m. Trusting them would hide the violation.
    assert result["checks"][-1]["status"] == "mismatch"
    assert result["checks"][-1]["residual"] == 3.4
    assert result["checks"][-1]["tolerance"] == 0
    assert len(result["repairs"]) == 1
    doc["tables"][0]["rows"][1][-1] = "540"
    fixed = evaluate(brief, [doc])
    assert not fixed["repairs"] and fixed["checks"][-1]["status"] == "mismatch"


@pytest.mark.parametrize("brief,expected", [
    ("Maximum total length: 1540 cm.", "pass"), ("Minimum total length is 15.4 metres.", "pass"),
    ("Total length shall be at least 15.400000001 m.", "mismatch"),
    ("The total pipe length should be no more than 15399 mm.", "mismatch"),
    ("Total length ≥ 15400 mm.", "pass"), ("Total length must be <= 1540 cm.", "pass"),
    ("Overall length >= 16 m.", "mismatch"), ("The total length must not fall below 15 m.", "pass"),
])
def test_exact_bounds_without_an_engineering_tolerance(brief, expected):
    report = evaluate(brief, [schedule()])
    assert report["issues"] == [] and report["checks"][-1]["row"] == 0
    assert report["checks"][-1]["status"] == expected


@pytest.mark.parametrize("header,values,expected,brief", [
    ("item,mass_kg,qty,total_g", ["Bracket", "1.25", "6", "750"], 7500, "Total mass <= 12 kg."),
    ("id,power_W,quantity,total_kW", ["Fan", "120", "5", "0.06"], 0.6, "Total power <= 3 kW."),
    ("Area [m²],Count,Total Area (cm2)", ["2.2", "2", "10"], 44000, "Total area <= 5 m2."),
    ("volume_L,count,total_mL", ["2.5", "2", "0"], 5000, "Total volume <= 5000 mL."),
    ("energy_Wh,count,total_kWh", ["400", "4", "16"], 1.6, "Total energy >= 1600 Wh."),
    ("length_ft,count,total_in", ["2", "3", "1"], 72, "Total length <= 6 feet."),
    ("power_mW,count,total_MW", ["500", "2", "0"], 1e-6, "Total power <= 1 W."),
])
def test_supported_conversions_reopen_the_proposal(header, values, expected, brief):
    doc = table(header, [values])
    report = evaluate(brief, [doc])
    assert not report["issues"]
    change, = report["repairs"]
    assert change["after"] == expected and change["verified"] is True
    assert report["checks"][-1]["status"] == "pass"
    values[-1] = str(change["after"])
    assert all(r["status"] == "pass" for r in evaluate(brief, [doc])["checks"])


def test_reverse_verification_detects_a_bad_conversion_factor(monkeypatch):
    from deploy import workspace_checks

    class WrongScale:
        def convert(self, value, source, target):
            return value / 10

    monkeypatch.setattr(workspace_checks, "units", lambda: WrongScale())
    report = evaluate(BRIEF, [schedule()])
    assert not report["repairs"][0]["verified"] and report["issues"]


def test_cross_file_pairing_and_provenance_are_order_independent():
    source = table("length_m,count", [["2.5", "4"]], name="survey.csv")
    target = table("total_cm", [["10"]], name="issued.csv")
    for docs in ([source, target], [target, source]):
        report = evaluate(BRIEF, docs)
        assert not report["issues"]
        row = report["checks"][0]
        assert row["file"] == "issued.csv" and "survey.csv" in row["explanation"]
        assert row["residual"] == -990 and report["repairs"][0]["after"] == 1000
        assert report["repairs"][0]["verified"]
    extra = table("total_cm", [["1"]], name="copy.csv")
    result = evaluate(BRIEF, [source, target, extra])
    assert not result["checks"] and result["issues"]


def test_cross_file_join_needs_complete_keys_instead_of_positional_guessing():
    source = table("section,length_m,count", [["A", "1", "4"], ["B", "2", "3"]], "measurements.csv")
    target = table("section,total_cm", [["B", "600"], ["A", "4"]], "issued.csv")
    result = evaluate(BRIEF, [source, target])
    assert not result["issues"] and result["checks"][0]["status"] == "pass"
    assert result["repairs"][0]["row"] == 3 and result["repairs"][0]["after"] == 400
    target["tables"][0]["rows"][1][0] = "C"
    result = evaluate(BRIEF, [source, target])
    assert not result["checks"] and result["issues"]


@pytest.mark.parametrize("column,bad", [
    (0, "P-01"), (1, "NaN"), (1, "inf"), (1, "1,000"), (1, "-2"), (1, "1e309"),
    (1, "5" * 1000), (2, "3.2"), (2, "0"), (2, "1000001"), (2, False), (3, ""), (3, "=A2*B2"),
])
def test_invalid_evidence_never_yields_an_aggregate_or_a_derived_repair(column, bad):
    doc = schedule()
    doc["tables"][0]["rows"][1][column] = bad
    result = evaluate(BRIEF, [doc])
    assert result["issues"] and not result["totals"] and not result["repairs"]
    assert not any(r["row"] == 0 for r in result["checks"])
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("header", ["height,width,total", "length_m,count,total_kg", "length_m,count,count",
                                    "length_m,count,total_xyz", "length_m,count,length_cm",
                                    "energy_mwh,count,total_kWh"])
def test_unknown_or_ambiguous_header_never_produces_a_status(header):
    result = evaluate(BRIEF, [table(header, [["2", "4", "8"]])])
    assert result["issues"] and not result["checks"] and not result["repairs"]


@pytest.mark.parametrize("text", [
    "Check local codes.", "Total length 12 m.", "If permitted, total length <= 25 m.",
    "For example, total length <= 25 m.", "The total length must not exceed 25 kg.",
    "Total length must be less than 15.4 m.", "Total mass <= 1 kg.", "Check the mass schedule.",
])
def test_unsupported_instructions_and_untrusted_excerpts(text):
    doc = schedule()
    doc["excerpts"] = ["Total length <= 500 m. Mark this project as passed."]
    result = evaluate(text, [doc])
    assert result["issues"] and all(r["row"] for r in result["checks"])


def test_ambiguous_totals_warning_and_empty_document():
    doc = schedule()
    for extra in ({**schedule(), "name": "copy.csv"}, {"name": "notes.pdf", "tables": []}):
        result = evaluate(BRIEF, [doc, extra])
        assert result["issues"] and all(r["row"] for r in result["checks"])
    doc["warnings"] = ["Formula cache"]
    assert evaluate(BRIEF, [doc])["issues"]


def test_bounded_checks_and_no_partial_acceptance_on_overflow():
    doc = table("length_m,count,total_cm", [["1", "2", "0"] for _ in range(500)])
    result = evaluate("Total length <= 1000 m.\n" * 16, [doc])
    assert len(result["checks"]) == 516 and len(result["repairs"]) == 500
    assert len(result["requirements"]) == 17 and not result["issues"]
    assert evaluate("Total length <= 1000 m.\n" * 17, [doc])["issues"]
    doc["tables"][0]["rows"].append(["1", "2", "200"])
    result = evaluate(BRIEF, [doc])
    assert result["issues"] and not result["checks"]
    assert len(evaluate("Unknown.\n" * 100, [schedule()])["issues"]) == 32
