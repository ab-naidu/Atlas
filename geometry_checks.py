"""Narrow, deterministic geometry checks. Required distances come from the task."""

from __future__ import annotations

import math
from pathlib import Path

from engineering_tools import _relative, open_project_file


# DXF INSUNITS code and metres per drawing unit.
_UNITS = {"in": (1, 0.0254), "ft": (2, 0.3048), "mm": (4, 0.001),
          "cm": (5, 0.01), "m": (6, 1.0)}
_FIELDS = {"ifc_clearance": ("guid", "against_guid"),
           "dxf_setback": ("boundary_layer", "feature_layer", "drawing_unit")}


def validate_geometry(spec):
    if not isinstance(spec, dict) or not isinstance(spec.get("kind"), str) or spec.get("kind") not in _FIELDS:
        raise ValueError("Choose ifc_clearance or dxf_setback")
    kind = spec["kind"]
    keys = _FIELDS[kind]
    if set(spec) - {"kind", "path", "member", "min_m", "id", "tool", "source", "mode", *keys}:
        raise ValueError("Unsupported geometry criterion")
    for key in ("path", *keys):
        value = spec.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > 1000 or "\0" in value:
            raise ValueError(f"Supply a valid {key}")
    target = Path(spec["path"])
    if "member" in spec:
        if target.suffix.lower() != ".zip":
            raise ValueError("A member requires a ZIP path")
        target = Path(_relative(spec["member"]))
    if target.suffix.lower() != (".ifc" if kind == "ifc_clearance" else ".dxf"):
        raise ValueError("The geometry file type must match the check")
    if kind == "dxf_setback":
        if spec.get("mode", "setback") not in ("setback", "buffer"):
            raise ValueError("Choose setback for site containment or buffer for obstacle separation")
        if spec["drawing_unit"] not in _UNITS:
            raise ValueError("Specify the drawing unit as m, mm, cm, in or ft")
        if spec["boundary_layer"].casefold() == spec["feature_layer"].casefold():
            raise ValueError("Choose two distinct layers")
    elif "mode" in spec:
        raise ValueError("mode applies only to DXF checks")
    elif spec["guid"] == spec["against_guid"]:
        raise ValueError("Choose two distinct products")
    minimum = spec.get("min_m")
    if type(minimum) not in (int, float) or not math.isfinite(minimum) or minimum <= 0:
        raise ValueError("min_m must be a positive project requirement in metres")


def _positive(n):
    if not math.isfinite(n) or n <= 0:
        raise ValueError("Invalid geometry length")
    return n


def _ifc_scale(model):
    from ifcopenshell.util.unit import calculate_unit_scale

    project, = model.by_type("IfcProject")
    unit, = (u for u in project.UnitsInContext.Units if getattr(u, "UnitType", None) == "LENGTHUNIT")
    # The library assumes metres when a length unit is absent. Require an explicit scale.
    for _ in range(8):
        if unit.is_a("IfcSIUnit") and unit.Name == "METRE" and unit.UnitType == "LENGTHUNIT":
            return _positive(calculate_unit_scale(model))
        if unit.is_a() != "IfcConversionBasedUnit" or unit.UnitType != "LENGTHUNIT":
            break
        _positive(unit.ConversionFactor.ValueComponent.wrappedValue)
        unit = unit.ConversionFactor.UnitComponent
    raise ValueError("Unsupported or missing IFC length scale")


def _profile(product, scale):
    """Return an orthonormal frame, a planar profile and its signed extrusion length."""
    import numpy as np
    from ifcopenshell.util.placement import get_axis2placement

    if not product.is_a("IfcProduct") or getattr(product, "HasOpenings", ()) or getattr(product, "HasProjections", ()):
        raise ValueError("Need an IFC product without Boolean modifiers")
    body, = (rep for rep in product.Representation.Representations if rep.RepresentationIdentifier == "Body")
    solid, = body.Items
    if solid.is_a() != "IfcExtrudedAreaSolid":
        raise ValueError("Need a single direct IFC extrusion per body")
    placement = product.ObjectPlacement
    frame = np.eye(4)
    for _ in range(64):
        if placement is None:
            break
        if not placement.is_a("IfcLocalPlacement"):
            raise ValueError("Unsupported IFC placement")
        frame = get_axis2placement(placement.RelativePlacement) @ frame
        placement = placement.PlacementRelTo
    else:
        raise ValueError("IFC placement chain too deep")
    if solid.Position:
        frame = frame @ get_axis2placement(solid.Position)
    x, y, z = solid.ExtrudedDirection.DirectionRatios
    if x or y or not math.isfinite(z) or z == 0:
        raise ValueError("Oblique and degenerate sweeps require a separate solid check")
    profile = solid.SweptArea
    if profile.ProfileType != "AREA":
        raise ValueError("Require an area profile")
    if getattr(profile, "Position", None):
        frame = frame @ get_axis2placement(profile.Position)
    rotation = frame[:3, :3]
    if not np.isfinite(frame).all() or not np.allclose(rotation.T @ rotation, np.eye(3), rtol=0, atol=1e-12):
        raise ValueError("Invalid profile coordinate frame")
    radius = 0.0
    if profile.is_a() == "IfcRectangleProfileDef":
        a, b = _positive(profile.XDim) / 2, _positive(profile.YDim) / 2
        points = [(-a, -b), (a, -b), (a, b), (-a, b)]
    elif profile.is_a() == "IfcCircleProfileDef":
        points = [(0., 0.)]
        radius = _positive(profile.Radius) * scale
    elif profile.is_a() == "IfcArbitraryClosedProfileDef" and profile.OuterCurve.is_a("IfcPolyline"):
        points = [pt.Coordinates for pt in profile.OuterCurve.Points]
        if not 4 <= len(points) <= 4097 or points[0] != points[-1] or any(len(p) != 2 for p in points):
            raise ValueError("Require a closed planar polyline")
    else:
        raise ValueError("Unsupported IFC profile")
    if not math.isfinite(radius):
        raise ValueError("Non-finite IFC radius")
    depth = _positive(_positive(solid.Depth) * scale)
    return (body.ContextOfItems.id(), rotation, frame[:3, 3] * scale, np.array(points) * scale,
            radius, math.copysign(depth, z))


def _ifc_distance(path, spec):
    import ifcopenshell
    import numpy as np
    from shapely.geometry import Point, Polygon

    model = ifcopenshell.open(str(path))
    scale = _ifc_scale(model)
    elements = model.by_guid(spec["guid"]), model.by_guid(spec["against_guid"])
    if elements[0].id() == elements[1].id():
        raise ValueError("Choose two distinct products")
    first, second = (_profile(e, scale) for e in elements)
    context, basis, origin = first[:3]
    shapes, intervals = [], []
    for ctx, frame, position, points, radius, depth in (first, second):
        local = basis.T @ frame
        if ctx != context or np.linalg.norm(local[:2, 2]) > 1e-12:
            raise ValueError("Require parallel right extrusions in one IFC context")
        delta = basis.T @ (position - origin)
        vertices = points @ local[:2, :2].T + delta[:2]
        end_z = delta[2] + local[2, 2] * depth
        if not np.isfinite(vertices).all() or not np.isfinite(delta).all() or not math.isfinite(end_z):
            raise ValueError("Non-finite IFC coordinates")
        face = Point(vertices[0]) if radius else Polygon(vertices)
        if face.is_empty or not face.is_valid:
            raise ValueError("Invalid IFC profile")
        shapes.append(face)
        intervals.append(sorted((delta[2], end_z)))
    # For parallel right extrusions, separation splits into independent planar and axial gaps.
    planar = max(shapes[0].distance(shapes[1]) - first[4] - second[4], 0.)
    (a, b), (c, d) = intervals
    axial = max(a - d, c - b, 0.)
    return {"distance_m": math.hypot(planar, axial), "profile_gap_m": float(planar),
            "axis_gap_m": float(axial), "method": "parallel IFC right extrusions"}


def _dxf_records(path):
    """Stream ASCII group pairs by entity. Refuse incomplete sections and oversized records."""
    with path.open(encoding="utf-8-sig") as f:
        entity = None
        pairs = []
        for line in f:
            code, value = int(line), next(f, None)
            if value is None:
                raise ValueError("Incomplete DXF group")
            value = value.strip()
            if code == 999:
                continue
            if code == 0:
                if entity is not None:
                    yield entity, pairs
                entity, pairs = value.upper(), []
            else:
                if entity is None or len(pairs) >= 25000:
                    raise ValueError("Invalid or oversized DXF record")
                pairs.append((code, value))
        if entity != "EOF" or pairs:
            raise ValueError("Missing or malformed DXF terminator")


def _single(pairs, key, default=None):
    values = [v for k, v in pairs if k == key]
    if not values and default is not None:
        return default
    if len(values) != 1:
        raise ValueError(f"Expected one group {key}")
    return values[0]


def _dxf_entity(entity, pairs, boundary):
    from shapely.geometry import LineString, Polygon

    if int(_single(pairs, 67, 0)) or _single(pairs, 410, "model").casefold() != "model":
        raise ValueError("Only model-space entities are supported")
    if any(float(v) != 0.0 for k, v in pairs if k in (30, 31, 38, 39, 40, 41, 42, 43, 210, 220)) or (
            float(_single(pairs, 230, 1)) != 1.0):
        raise ValueError("Require zero-width straight segments in the XY plane")
    if entity == "LINE" and not boundary:
        points = [(float(_single(pairs, k)), float(_single(pairs, k + 10))) for k in (10, 11)]
        closed = False
    elif entity == "LWPOLYLINE":
        count = int(_single(pairs, 90))
        coords = [(k, float(v)) for k, v in pairs if k in (10, 20)]
        if not 2 <= count <= 4096 or [k for k, _ in coords] != [10, 20] * count:
            raise ValueError("Invalid DXF polyline vertices")
        points = [(coords[i][1], coords[i + 1][1]) for i in range(0, len(coords), 2)]
        closed = bool(int(_single(pairs, 70, 0)) & 1)
    else:
        raise ValueError("Use a closed LWPOLYLINE boundary and LINE or LWPOLYLINE features")
    if boundary and not closed:
        raise ValueError("Open site boundary")
    if not all(math.isfinite(x) and math.isfinite(y) for x, y in points):
        raise ValueError("Non-finite DXF vertices")
    shape = Polygon(points) if closed else LineString(points)
    if not shape.is_valid or shape.is_empty or shape.length == 0:
        raise ValueError("Invalid DXF shape")
    return shape


def _dxf_distance(path, spec):
    code, scale = _UNITS[spec["drawing_unit"]]
    buffer = spec.get("mode") == "buffer"
    layers = [spec[k].casefold() for k in ("boundary_layer", "feature_layer")]
    section = boundary = None
    features = []
    have_entities = False
    for entity, pairs in _dxf_records(path):
        if entity == "SECTION":
            if section is not None or not pairs or pairs[0][0] != 2:
                raise ValueError("Invalid DXF section")
            section = pairs[0][1].upper()
            if section == "HEADER":
                for i, pair in enumerate(pairs):
                    if pair == (9, "$INSUNITS"):
                        k, value = pairs[i+1]
                        if k != 70 or int(value) not in (0, code):
                            raise ValueError("DXF drawing_unit conflicts with INSUNITS")
            if section == "ENTITIES":
                if have_entities:
                    raise ValueError("Duplicate DXF ENTITIES")
                have_entities = True
        elif entity == "ENDSEC":
            if section is None:
                raise ValueError("Unexpected DXF section end")
            section = None
        elif section == "ENTITIES":
            if entity in {"INSERT", "MINSERT"}:
                raise ValueError("Resolve block instances before checking setback")
            layer = _single(pairs, 8, "0").casefold()
            if layer == layers[0]:
                if boundary is not None:
                    raise ValueError("Ambiguous site boundary")
                boundary = _dxf_entity(entity, pairs, not buffer)
            elif layer == layers[1]:
                if len(features) >= 1024:
                    raise ValueError("Too many features for setback review")
                features.append(_dxf_entity(entity, pairs, False))
    if section or boundary is None or not features:
        raise ValueError("Incomplete DXF or required layers missing")
    reference = boundary if buffer else boundary.exterior
    distances = [reference.distance(feature) * scale for feature in features]
    if not all(math.isfinite(d) for d in distances):
        raise ValueError("Could not establish all DXF distances")
    if buffer:
        return {"method": "planar DXF obstacle buffer", "distance_m": min(distances),
                "features": len(features)}
    inside = all(boundary.covers(feature) for feature in features)
    return {"method": "planar DXF containment and edge distance", "distance_m": min(distances),
            "all_inside": inside, "features": len(features)}


def check_geometry(path, spec):
    """Check one declaration, disallowing a successful result on unsupported or partial data."""
    try:
        validate_geometry(spec)
        with open_project_file(Path(path), spec.get("member")) as source:
            if not 0 < source.stat().st_size <= 16 * 1024**2:
                raise ValueError("Geometry file must fit the 16 MiB verification limit")
            data = (_ifc_distance if spec["kind"] == "ifc_clearance" else _dxf_distance)(source, spec)
        actual = data["distance_m"]
        if not math.isfinite(actual):
            raise ValueError("Could not establish a finite distance")
        passed = data.get("all_inside", True) and actual >= spec["min_m"]
        return {"status": "pass" if passed else "mismatch", "min_m": spec["min_m"], **data}
    except Exception as exc:
        return {"status": "inconclusive", "reason": str(exc)[:250] or type(exc).__name__}
