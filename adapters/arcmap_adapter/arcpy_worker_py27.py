# -*- coding: utf-8 -*-
"""ArcMap 10.8 Headless Worker (STRICT Python 2.7.16 32-bit syntax).
Supports one-shot mode AND unbuffered --daemon JSON-Lines mode (0.04s/call).
"""
import codecs
import json
import os
import sys
import traceback

import arcpy

arcpy.env.overwriteOutput = True


def _cleanup_memory():
    try:
        arcpy.Delete_management("in_memory")
    except Exception:
        pass


def handle_inspect_workspace(params):
    shp_dir = params["shp_dir"]
    arcpy.env.workspace = shp_dir
    shps = arcpy.ListFeatureClasses("*.shp") or []
    layers = []
    for name in shps:
        full_path = os.path.join(shp_dir, name)
        desc = arcpy.Describe(full_path)
        sr = desc.spatialReference
        count = int(arcpy.GetCount_management(full_path).getOutput(0))
        fields = [f.name for f in arcpy.ListFields(full_path)]
        long_fields = [fn for fn in fields if len(fn) > 10]
        layers.append({
            "name": name,
            "shape_type": desc.shapeType,
            "feature_count": count,
            "crs_name": sr.name if sr else "Unknown",
            "crs_type": sr.type if sr else "Unknown",
            "crs_factory_code": sr.factoryCode if sr else 0,
            "fields": fields,
            "dbf_10char_ok": len(long_fields) == 0,
            "long_fields": long_fields,
        })
    _cleanup_memory()
    return {
        "arcpy_version": arcpy.GetInstallInfo().get("Version", "10.8"),
        "shp_dir": shp_dir,
        "layer_count": len(layers),
        "layers": layers,
    }


def handle_export_thematic_map(params):
    mxd = arcpy.mapping.MapDocument(params["mxd_template"])
    df = arcpy.mapping.ListDataFrames(mxd)[0]
    matches = arcpy.mapping.ListLayers(mxd, params["layer_name"], df)
    if not matches:
        raise ValueError("Layer not found in MXD: " + params["layer_name"])
    lyr = matches[0]
    if params.get("kpi_table"):
        arcpy.JoinField_management(
            lyr.dataSource,
            params["join_key"],
            params["kpi_table"],
            params["kpi_key"],
            params.get("fields", []),
        )
    if params.get("metric_field") and lyr.symbologyType == "GRADUATED_COLORS":
        lyr.symbology.valueField = params["metric_field"]
        lyr.symbology.reclassify()
    out_png = params["out_png"]
    dpi = int(params.get("dpi", 300))
    arcpy.mapping.ExportToPNG(mxd, out_png, resolution=dpi)
    del mxd
    _cleanup_memory()
    return {"out_png": out_png, "dpi": dpi}


def handle_taz_spatial_join(params):
    arcpy.SpatialJoin_analysis(
        params["target_fc"],
        params["join_fc"],
        params["out_fc"],
        "JOIN_ONE_TO_ONE",
        "KEEP_ALL",
    )
    count = int(arcpy.GetCount_management(params["out_fc"]).getOutput(0))
    _cleanup_memory()
    return {"out_fc": params["out_fc"], "feature_count": count}


HANDLERS = {
    "inspect_workspace": handle_inspect_workspace,
    "export_thematic_map": handle_export_thematic_map,
    "taz_spatial_join": handle_taz_spatial_join,
}


def _dispatch(job):
    try:
        action = job["action"]
        if action == "__ping__":
            return {"status": "ok", "data": {"pong": True, "arcpy_version": arcpy.GetInstallInfo().get("Version", "10.8")}}, 0
        if action not in HANDLERS:
            raise KeyError("Unsupported arcpy action: " + action)
        data = HANDLERS[action](job.get("params", {}))
        return {"status": "ok", "data": data}, 0
    except Exception as exc:
        return {
            "status": "error",
            "error": unicode(exc) if isinstance(exc, Exception) else str(exc),
            "trace": traceback.format_exc(),
        }, 1


def run_daemon():
    """Unbuffered binary fd pipe loop (fixes Py2.7 codecs.getreader pipe deadlock)."""
    in_stream = os.fdopen(sys.stdin.fileno(), "rb", 0)
    out_fd = sys.stdout.fileno()
    while True:
        raw = in_stream.readline()
        if not raw:
            break
        line = raw.strip()
        if not line:
            continue
        job = json.loads(line.decode("utf-8"))
        if job.get("action") == "__shutdown__":
            resp = json.dumps({"status": "ok", "data": {"shutdown": True}}, ensure_ascii=False).encode("utf-8") + "\n"
            os.write(out_fd, resp)
            break
        payload, _ = _dispatch(job)
        out_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8") + "\n"
        os.write(out_fd, out_bytes)


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--daemon":
        run_daemon()
        sys.exit(0)

    req_path = sys.argv[1]
    res_path = sys.argv[2]
    with codecs.open(req_path, "r", "utf-8") as f:
        job = json.load(f)
    payload, rc = _dispatch(job)
    with codecs.open(res_path, "w", "utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    sys.exit(rc)


if __name__ == "__main__":
    main()
