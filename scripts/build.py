"""Build site/data/boundaries.geojson from the LWSD map PDFs.

Usage: .venv/Scripts/python scripts/build.py
"""
import json
import os
import sys

import numpy as np
import shapely
from shapely.affinity import affine_transform
from shapely.geometry import mapping

sys.path.insert(0, os.path.dirname(__file__))
import georef  # noqa: E402
from pdfmap import read_map  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDFS = os.path.join(ROOT, "data", "pdfs")
OUT = os.path.join(ROOT, "site", "data")

AREAS = {
    "Juanita": "JuanitaArea",
    "Lake Washington": "LWArea",
    "Eastlake / Redmond": "EastRedArea",
}
SCENARIOS = {"current": "CurrentMap", "A": "ScenarioAMap", "B": "ScenarioBMap", "C": "ScenarioCMap"}
SIMPLIFY_PT = 0.4


def to_lonlat(geom):
    return shapely.transform(geom, lambda xy: np.column_stack(georef.to_ll.transform(xy[:, 0], xy[:, 1])))


def main():
    schools = georef.load_osm_schools(os.path.join(ROOT, "data", "osm", "schools.json"))
    roads = georef.OsmRoads(os.path.join(ROOT, "data", "osm", "roads.json"))

    features, report = [], []
    sp_zones = {s: [] for s in SCENARIOS}
    for area, prefix in AREAS.items():
        for scen, suffix in SCENARIOS.items():
            path = os.path.join(PDFS, prefix + suffix + ".pdf")
            page = read_map(path)
            fit = georef.georeference(page, schools, roads)
            A = fit["affine"]
            # shapely affine: [a, b, d, e, xoff, yoff] for x' = a x + b y + xoff
            params = [A[0, 0], A[1, 0], A[0, 1], A[1, 1], A[2, 0], A[2, 1]]
            report.append({
                "map": os.path.basename(path),
                "anchors": len(fit["anchors"]),
                "anchor_rms_m": round(fit["anchor_rms_m"]),
                "road_matched_pct": round(fit["road_matched_pct"]),
                "road_median_m": round(fit["road_median_m"], 1),
                "road_within_3m_pct": round(fit["road_within_3m_pct"]),
            })
            colors = {name: "#%02x%02x%02x" % tuple(round(c * 255) for c in key)
                      for key, name in page.legend.items()}
            for school, geom in sorted(page.zones.items()):
                geom = geom.simplify(SIMPLIFY_PT, preserve_topology=True)
                sp = affine_transform(geom, params)
                sp_zones[scen].append((area, school, sp))
                ll = to_lonlat(sp)
                features.append({
                    "type": "Feature",
                    "properties": {"scenario": scen, "area": area, "school": school, "color": colors[school]},
                    "geometry": _round(mapping(ll)),
                })

    # Neighbouring maps should meet edge to edge; large overlaps mean a bad fit.
    for scen, zones in sp_zones.items():
        for i, (a1, s1, g1) in enumerate(zones):
            for a2, s2, g2 in zones[i + 1:]:
                if a1 == a2:
                    continue
                ov = g1.intersection(g2).area * georef.GROUND_M**2 / 4046.86  # acres
                if ov > 1:
                    report.append({"overlap": scen, "a": f"{a1}: {s1}", "b": f"{a2}: {s2}", "acres": round(ov, 1)})

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "boundaries.geojson"), "w") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f, separators=(",", ":"))
    with open(os.path.join(ROOT, "data", "feeders.json")) as f:
        feeders = json.load(f)
    with open(os.path.join(OUT, "feeders.json"), "w") as f:
        json.dump(feeders, f, indent=1)
    with open(os.path.join(ROOT, "data", "build_report.json"), "w") as f:
        json.dump(report, f, indent=1)
    for r in report:
        print(r)


def _round(geom):
    def r(c):
        if isinstance(c[0], (int, float)):
            return [round(c[0], 6), round(c[1], 6)]
        return [r(x) for x in c]
    geom["coordinates"] = r(geom["coordinates"])
    return geom


if __name__ == "__main__":
    main()
