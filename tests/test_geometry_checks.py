import asyncio
import math
import zipfile

import pytest

from geometry_checks import check_geometry, validate_geometry


DXF = {"path": "site.dxf", "kind": "dxf_setback", "boundary_layer": "Lot",
       "feature_layer": "Proposed", "drawing_unit": "mm", "min_m": 1.0}


def polyline(layer, vertices):
    return (f"0\nLWPOLYLINE\n8\n{layer}\n90\n{len(vertices)}\n70\n1\n"
            + "".join(f"10\n{x}\n20\n{y}\n" for x, y in vertices))


LOT = polyline("Lot", [(0, 0), (10000, 0), (10000, 10000), (0, 10000)])
LINE = "0\nLINE\n8\nProposed\n10\n1000\n20\n3000\n11\n6000\n21\n3000\n"


def dxf(tmp_path, contents):
    path = tmp_path / "site.dxf"
    path.write_text("0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n"
                    "0\nSECTION\n2\nENTITIES\n" + contents + "0\nENDSEC\n0\nEOF\n",
                    encoding="ascii")
    return path


def test_dxf_checks_every_feature_and_honours_scale(tmp_path):
    line = dxf(tmp_path, LOT + LINE)
    assert check_geometry(line, DXF)["status"] == "pass"
    assert check_geometry(line, {**DXF, "drawing_unit": "m"})["status"] == "inconclusive"
    footprint = polyline("Proposed", [(500, 500), (500, 2000), (1500, 2000), (1500, 500)])
    path = dxf(tmp_path, LOT + LINE + footprint)
    package = tmp_path / "deliverables.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.write(path, "drawings/site.dxf")
    result = check_geometry(package, {**DXF, "path": package.name, "member": "drawings/site.dxf"})
    assert result["status"] == "mismatch"
    assert result["distance_m"] == 0.5
    assert result["all_inside"] and result["features"] == 2


def test_design_action_registers_criterion_and_reads_the_revised_file(tmp_path):
    from task_tools import TaskTools

    class Session:
        async def read_file(self, name):
            return (tmp_path / name).read_bytes()

    tools = TaskTools(Session())
    action = {**DXF, "tool": "verify_design", "id": "lot", "source": "Site criterion 3"}
    dxf(tmp_path, LOT + LINE.replace("1000", "900"))
    assert asyncio.run(tools.run(action))["status"] == "mismatch"
    dxf(tmp_path, LOT + LINE)
    assert asyncio.run(tools.run(tools.checks["lot"]))["status"] == "pass"


def test_dxf_rejects_remote_external_feature_even_when_distance_exceeds_limit(tmp_path):
    outside = LINE.replace("3000", "-3000")
    result = check_geometry(dxf(tmp_path, LOT + outside), DXF)
    assert result["distance_m"] == 3.0
    assert not result["all_inside"] and result["status"] == "mismatch"


def test_dxf_buffer_treats_a_closed_obstacle_as_solid(tmp_path):
    buffer = {**DXF, "mode": "buffer"}
    inside = check_geometry(dxf(tmp_path, LOT + LINE), buffer)
    assert inside["status"] == "mismatch" and inside["distance_m"] == 0
    outside = check_geometry(dxf(tmp_path, LOT + LINE.replace("3000", "-3000")), buffer)
    assert outside["status"] == "pass" and outside["distance_m"] == 3.0
    corridor = LINE.replace("Proposed", "Lot").replace("3000", "4100")
    result = check_geometry(dxf(tmp_path, corridor + LINE), buffer)
    assert result["status"] == "pass" and result["distance_m"] == pytest.approx(1.1)
    with pytest.raises(ValueError):
        validate_geometry({**DXF, "mode": "buffers"})


def test_dxf_crossing_concave_site_fails_despite_both_endpoints_inside(tmp_path):
    lot = polyline("Lot", [(0, 0), (10000, 0), (10000, 10000), (5000, 10000),
                           (5000, 2000), (4000, 2000), (4000, 10000), (0, 10000)])
    result = check_geometry(dxf(tmp_path, lot + LINE), DXF)
    assert result["status"] == "mismatch"
    assert result["distance_m"] == 0
    assert not result["all_inside"]


@pytest.mark.parametrize("source", [
    LOT, LOT + LOT + LINE, LOT + LINE + "0\nINSERT\n8\n0\n",
    LOT.replace("70\n1\n", "70\n0\n") + LINE,
    LOT + LINE + "42\n1\n", LOT + LINE + "30\n50\n", LOT + LINE.replace("3000", "NaN"),
    LOT + "0\nSPLINE\n8\nProposed\n", LOT + LINE + "0\nCIRCLE\n8\nProposed\n",
])
def test_dxf_never_passes_incomplete_or_unsupported_geometry(tmp_path, source):
    assert check_geometry(dxf(tmp_path, source), DXF)["status"] == "inconclusive"


@pytest.mark.parametrize("threshold", [0, -1, math.nan, math.inf, True, "0.1"])
def test_minimum_must_be_explicit_positive_and_finite(threshold):
    with pytest.raises(ValueError):
        validate_geometry({**DXF, "min_m": threshold})


def ifc_pair(tmp_path, delta, *, circle=False, skew=False, units=True):
    import ifcopenshell as ifc
    from ifcopenshell.guid import new

    file = ifc.file(schema="IFC4")
    c = math.sqrt(.5)

    def position(x, y, z):
        return file.createIfcAxis2Placement3D(file.createIfcCartesianPoint((float(x), float(y), float(z))))

    context = file.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5, position(0, 0, 0))
    mm = file.createIfcSIUnit(UnitType="LENGTHUNIT", Prefix="MILLI", Name="METRE")
    file.createIfcProject(GlobalId=new(), RepresentationContexts=[context],
                          UnitsInContext=file.createIfcUnitAssignment([mm]) if units else None)
    parent = file.createIfcLocalPlacement(None, position(7000, 12000, 750))
    ids = [new(), new()]
    for i, (x, y, z) in enumerate(((0, 0, 0), delta)):
        place = position(x, y, z)
        place.RefDirection = file.createIfcDirection((c, c, 0.))
        place.Axis = file.createIfcDirection((0., 0., 1.))
        if circle:
            profile = file.createIfcCircleProfileDef("AREA", None, None, 100.)
        else:
            profile = file.createIfcRectangleProfileDef("AREA", None, None, 3000., 200.)
        direction = file.createIfcDirection((1. if skew and i else 0., 0., 1.))
        solid = file.createIfcExtrudedAreaSolid(profile, position(0, 0, 0), direction, 1000.)
        rep = file.createIfcShapeRepresentation(context, "Body", "SweptSolid", [solid])
        file.createIfcWall(GlobalId=ids[i], ObjectPlacement=file.createIfcLocalPlacement(parent, place),
                           Representation=file.createIfcProductDefinitionShape(Representations=[rep]))
    path = tmp_path / "test.ifc"
    file.write(str(path))
    return path, {"kind": "ifc_clearance", "path": path.name, "guid": ids[0], "against_guid": ids[1],
                  "min_m": 0.4}


def test_rotated_ifc_bodies_have_overlapping_world_boxes_but_clear_gap(tmp_path):
    # Parallel walls at 45 degrees, 700 mm apart on centre and each 200 mm thick.
    shift = 700 / math.sqrt(2)
    path, spec = ifc_pair(tmp_path, (-shift, shift, 0))
    result = check_geometry(path, spec)
    assert result["status"] == "pass", result
    assert result["distance_m"] == pytest.approx(0.5)
    assert check_geometry(path, {**spec, "min_m": 0.51})["status"] == "mismatch"


def test_circular_ifc_separation_uses_radial_and_axial_gaps(tmp_path):
    path, spec = ifc_pair(tmp_path, (500, 0, 1400), circle=True)
    result = check_geometry(path, spec)
    assert result["distance_m"] == pytest.approx(0.5)
    assert result["axis_gap_m"] == pytest.approx(0.4)
    assert result["profile_gap_m"] == pytest.approx(0.3)
    assert result["status"] == "pass"


def test_ifc_overlapping_solids_and_incomplete_evidence(tmp_path):
    path, spec = ifc_pair(tmp_path, (20, 10, 50))
    assert check_geometry(path, spec)["status"] == "mismatch"
    assert check_geometry(path, {**spec, "against_guid": spec["guid"]})["status"] == "inconclusive"
    assert check_geometry(*ifc_pair(tmp_path, (2000, 0, 100), skew=True))["status"] == "inconclusive"
    assert check_geometry(*ifc_pair(tmp_path, (2000, 0, 100), units=False))["status"] == "inconclusive"
