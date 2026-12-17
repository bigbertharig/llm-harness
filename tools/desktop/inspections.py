"""Bounded domain checks used by the desktop stdio server."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent


def inspect_solidworks(ctx):
    import win32com.client as com
    sw = com.GetActiveObject("SldWorks.Application")
    doc = sw.ActiveDoc
    result = {"revision": sw.RevisionNumber, "open_documents": sw.GetDocumentCount}
    if doc is None:
        return dict(result, active_type="none")
    result.update(active_type={1: "part", 2: "assembly", 3: "drawing"}.get(doc.GetType, "other"),
                  unsaved=bool(doc.GetSaveFlag))
    if result["active_type"] == "assembly":
        top = doc.GetComponentCount(True)
        total = doc.GetComponentCount(False)
        if not 0 <= top <= total <= 5000:
            raise ValueError("Assembly exceeds inspection budget")
        items = doc.GetComponents(False) or ()
        suppressed = sum(bool(com.Dispatch(x).IsSuppressed) for x in items)
        if len(items) != total or doc.GetComponentCount(True) != top or doc.GetComponentCount(False) != total:
            raise ValueError("Assembly changed")
        result.update(top_level=top, total=total, nested=total-top, suppressed=suppressed)
    if sw.ActiveDoc != doc or bool(doc.GetSaveFlag) != result["unsaved"]:
        raise ValueError("Active document changed")
    return result


def inspect_processing(ctx):
    import win32gui
    if win32gui.GetWindowText(win32gui.GetForegroundWindow()) != "GeoLibre Desktop":
        raise ValueError("GeoLibre must be in front")
    run = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                          str(HERE/"geolibre.ps1"), sys.executable],
                         text=True, capture_output=True, check=True, timeout=20)
    result = json.loads(run.stdout)
    if not result["opened"] or not result["restored"]:
        raise RuntimeError("Check GeoLibre menu state")
    return result


def inspect_layer(ctx):
    from shapely.geometry import shape
    if ctx.layer.stat().st_size > 2_000_000:
        raise ValueError("Layer too large")
    raw = ctx.layer.read_bytes()
    layer = json.loads(raw)
    if layer.get("type") != "FeatureCollection" or "crs" in layer or not 1 <= len(layer["features"]) <= 100:
        raise ValueError("Expected 1 to 100 WGS84 features")
    features = []
    for feature in layer["features"]:
        g = shape(feature["geometry"])
        if g.is_empty or not g.is_valid or g.geom_type not in ("Polygon", "MultiPolygon"):
            raise ValueError("Expected valid polygons")
        west, south, east, north = g.bounds
        if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
            raise ValueError("Outside WGS84")
        features.append({"type": "Feature", "geometry": feature["geometry"], "properties": {}})
    path = (Path(os.environ["LOCALAPPDATA"]) / "GeoLibre Desktop/_up_/_up_/_up_/backend"
            / "geolibre_server/geolibre_server/vector_ops.py")
    spec = importlib.util.spec_from_file_location("geolibre_ops", path)
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    data = {"type": "FeatureCollection", "features": features}
    centers, _ = engine.run_vector_tool("centroids", data, None, {})
    box, _ = engine.run_vector_tool("bounding-box", data, None, {})
    bounds = shape(box["features"][0]["geometry"]).bounds
    points = [f["geometry"]["coordinates"] for f in centers["features"]]
    if len(points) != len(features):
        raise ValueError("Incomplete centroids")
    result = {"sha256": hashlib.sha256(raw).hexdigest(), "crs": "EPSG:4326", "features": len(features),
              "bounds": dict(zip(("west", "south", "east", "north"), bounds)),
              "centroids": [{"index": i, "longitude": round(x, 7), "latitude": round(y, 7)}
                            for i, (x, y) in enumerate(points)], "qgis_check": "not_requested"}
    if ctx.qgis_python:
        run = subprocess.run([str(ctx.qgis_python.resolve(strict=True)), "qgis_check.py"],
                             cwd=HERE, input=json.dumps([shape(f["geometry"]).wkt for f in features]),
                             text=True, capture_output=True, timeout=40, check=True)
        check = json.loads(run.stdout.strip().splitlines()[-1])
        result["qgis"] = check
        result["qgis_check"] = "match" if (
            check["valid"] and check["features"] == len(features) and len(check["bounds"]) == 4
            and all(abs(x-y) < 1e-7 for x, y in zip(bounds, check["bounds"]))) else "mismatch"
    return result


def inspect_3mf(ctx):
    from defusedxml.ElementTree import fromstring
    with ZipFile(ctx.model) as package:
        members = [m for m in package.infolist() if m.filename.lower().endswith(".model")]
        if len(members) != 1 or members[0].file_size > 12_000_000:
            raise ValueError("Expected one bounded model")
        raw = package.read(members[0])
    root = fromstring(raw, forbid_dtd=True)
    if root.tag.split("}")[-1] != "model":
        raise ValueError("Missing model")
    objects = root.findall("./{*}resources/{*}object")
    ids = {o.attrib["id"] for o in objects}
    if len(ids) != len(objects) or not ids:
        raise ValueError("Invalid object IDs")
    items = root.findall("./{*}build/{*}item")
    components = root.findall(".//{*}component")
    refs = [row.attrib["objectid"] for row in items+components]
    return {"model_xml_sha256": hashlib.sha256(raw).hexdigest(), "unit": root.get("unit", "millimeter"),
            "objects": len(ids), "mesh_objects": sum(o.find("{*}mesh") is not None for o in objects),
            "build_items": len(items), "component_links": len(components),
            "explicit_transforms": sum("transform" in el.attrib for el in items+components),
            "triangles": len(root.findall(".//{*}triangle")),
            "unresolved_local_references": sum(ref not in ids for ref in refs)}
