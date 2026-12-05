"""Fit PDF page coordinates to real-world coordinates.

The maps carry no georeferencing, so we:
  1. take a rough affine fit from school labels on the map to school
     locations in OpenStreetMap, then
  2. refine it with ICP: the map's street centerlines are matched against
     OSM street centerlines until the fit stops improving.

Everything is fit in Web Mercator (EPSG:3857). The layouts are drawn in
it, so page -> Web Mercator is affine; fitting in State Plane instead leaves
~60 m of error at the map edges from Mercator's latitude-dependent scale.
Distances below are in Web Mercator units (~0.67 ground metres here).
"""
import json
import math
import re

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

FIT_CRS = "EPSG:3857"
to_sp = Transformer.from_crs("EPSG:4326", FIT_CRS, always_xy=True)
GROUND_M = math.cos(math.radians(47.68))  # Web Mercator unit -> ground metres here
to_ll = Transformer.from_crs(FIT_CRS, "EPSG:4326", always_xy=True)

ROAD_COLOR = (0.204, 0.204, 0.204)
LWSD_BBOX = (-122.26, 47.58, -121.95, 47.78)  # lon/lat, excludes Seattle's same-named schools

# Map label -> word(s) that identify the school in its OSM name.
SCHOOL_KEYS = {
    "Alcott ES": "Alcott", "Audubon ES": "Audubon", "Bell ES": "Bell Elementary",
    "Blackwell ES": "Blackwell", "Carson ES": "Carson", "Barton ES": "Clara Barton",
    "Clara Barton ES": "Clara Barton", "Dickinson ES": "Dickinson", "Einstein ES": "Einstein",
    "Baker ES": "Ella Baker", "Ella Baker ES": "Ella Baker", "Franklin ES": "Franklin Elementary",
    "Frost ES": "Frost", "Juanita ES": "Juanita Elementary", "Keller ES": "Keller",
    "Kirk ES": "Kirk", "Lakeview ES": "Lakeview", "Mann ES": "Mann", "McAuliffe ES": "McAuliffe",
    "Mead ES": "Mead", "Muir ES": "Muir", "Redmond ES": "Redmond Elementary",
    "Rockwell ES": "Rockwell", "Parks ES": "Rosa Parks", "Rosa Parks ES": "Rosa Parks",
    "Rose Hill ES": "Rose Hill Elementary", "Rush ES": "Rush", "Sandburg ES": "Sandburg",
    "Smith ES": "Smith", "Thoreau ES": "Thoreau", "Twain ES": "Twain", "Wilder ES": "Wilder",
    "Evergreen MS": "Evergreen Middle", "Finn Hill MS": "Finn Hill", "Inglewood MS": "Inglewood",
    "Kamiakin MS": "Kamiakin", "Kirkland MS": "Kirkland Middle", "Redmond MS": "Redmond Middle",
    "Rose Hill MS": "Rose Hill Middle", "Timberline MS": "Timberline",
    "Eastlake HS": "Eastlake High", "Juanita HS": "Juanita High",
    "Lake Washington HS": "Lake Washington High", "Redmond HS": "Redmond High",
}


def load_osm_schools(path):
    data = json.load(open(path, encoding="utf8"))
    out = {}
    for e in data["elements"]:
        name = e.get("tags", {}).get("name", "")
        c = e.get("center", e)
        lon, lat = c.get("lon"), c.get("lat")
        if lon is None:
            continue
        if not (LWSD_BBOX[0] <= lon <= LWSD_BBOX[2] and LWSD_BBOX[1] <= lat <= LWSD_BBOX[3]):
            continue
        for label, key in SCHOOL_KEYS.items():
            if re.search(r"\b" + re.escape(key) + r"\b", name) and label not in out:
                out[label] = to_sp.transform(lon, lat)
    return out


class OsmRoads:
    """OSM road centerlines as densified points (Web Mercator) with unit
    normals, so ICP can measure distance to the line rather than the point."""

    def __init__(self, path, step=4.0):
        data = json.load(open(path, encoding="utf8"))
        pts, normals = [], []
        for e in data["elements"]:
            geom = e.get("geometry")
            if not geom:
                continue
            xs, ys = to_sp.transform([g["lon"] for g in geom], [g["lat"] for g in geom])
            line = list(zip(xs, ys))
            for (x0, y0), (x1, y1) in zip(line, line[1:]):
                length = math.hypot(x1 - x0, y1 - y0)
                if length == 0:
                    continue
                n = (-(y1 - y0) / length, (x1 - x0) / length)
                for p in _densify([(x0, y0), (x1, y1)], step)[:-1]:
                    pts.append(p)
                    normals.append(n)
        self.pts = np.array(pts)
        self.normals = np.array(normals)
        self.tree = cKDTree(self.pts)


def _densify(line, step):
    out = []
    for (x0, y0), (x1, y1) in zip(line, line[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        for i in range(n):
            t = i / n
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    if line:
        out.append(line[-1])
    return out


def pdf_road_points(page, step_pt=3.0):
    pts = []
    for d in page.drawings:
        if d["type"] != "s" or d.get("color") is None:
            continue
        if tuple(round(v, 3) for v in d["color"]) != ROAD_COLOR:
            continue
        for it in d["items"]:
            if it[0] == "l":
                pts.extend(_densify([(it[1].x, it[1].y), (it[2].x, it[2].y)], step_pt))
            elif it[0] == "c":
                pts.extend(_densify([(it[1].x, it[1].y), (it[4].x, it[4].y)], step_pt))
    return np.array(pts)


def pdf_school_labels(page):
    lines = {}
    for w in page.words:
        lines.setdefault((w[5], w[6]), []).append(w)
    labels = {}
    for ws in lines.values():
        text = " ".join(w[4] for w in ws)
        text = re.sub(r"\s+", " ", text).strip()
        if text in SCHOOL_KEYS:
            x = (min(w[0] for w in ws) + max(w[2] for w in ws)) / 2
            y = (min(w[1] for w in ws) + max(w[3] for w in ws)) / 2
            labels.setdefault(text, []).append((x, y))
    return labels


def fit_affine(src, dst, weights=None):
    """Least-squares affine: dst ~= [x y 1] @ A, A is 3x2."""
    X = np.column_stack([src, np.ones(len(src))])
    if weights is not None:
        w = np.sqrt(weights)[:, None]
        A, *_ = np.linalg.lstsq(X * w, dst * w, rcond=None)
    else:
        A, *_ = np.linalg.lstsq(X, dst, rcond=None)
    return A


def apply(A, pts):
    pts = np.asarray(pts, dtype=float)
    return np.column_stack([pts, np.ones(len(pts))]) @ A


def initial_fit(page, schools):
    labels = pdf_school_labels(page)
    src, dst, names = [], [], []
    for label, positions in labels.items():
        if label in schools:
            for p in positions:
                src.append(p)
                dst.append(schools[label])
                names.append(label)
    src, dst = np.array(src), np.array(dst)
    if len(src) < 3:
        raise RuntimeError(f"only {len(src)} school anchors on {page.path}")
    # Some labels sit far from their school (legend entries, callouts), so
    # RANSAC a north-up similarity transform (page y points down) over pairs.
    best = None
    for i in range(len(src)):
        for j in range(i + 1, len(src)):
            ds, dd = src[j] - src[i], dst[j] - dst[i]
            ns = np.hypot(*ds)
            if ns < 200:
                continue
            k = np.hypot(*dd) / ns
            sim = np.array([[k, 0], [0, -k], [0, 0]])
            sim[2] = dst[i] - src[i] @ sim[:2]
            resid = np.linalg.norm(apply(sim, src) - dst, axis=1)
            inliers = resid < 1000
            if best is None or inliers.sum() > best.sum():
                best = inliers
    keep = best
    A = fit_affine(src[keep], dst[keep])
    resid = np.linalg.norm(apply(A, src) - dst, axis=1)
    keep = resid < 600
    A = fit_affine(src[keep], dst[keep])
    resid = np.linalg.norm(apply(A, src) - dst, axis=1)
    return A, [n for n, k in zip(names, keep) if k], resid[keep]


def _line_dist(A, pdf_pts, roads, r):
    """Distance from each projected map point to the nearest OSM road line."""
    proj = apply(A, pdf_pts)
    dist, idx = roads.tree.query(proj, distance_upper_bound=r)
    ok = np.isfinite(dist)
    idx = np.where(ok, idx, 0)
    n = roads.normals[idx]
    perp = np.abs(np.einsum("ij,ij->i", proj - roads.pts[idx], n))
    return ok, idx, perp


def icp(A, pdf_pts, roads, radii=(600, 400, 300, 200, 150, 100, 60, 40, 25)):
    """Point-to-line ICP. Map streets the OSM extract lacks (private drives,
    cul-de-sac stubs) fall outside the shrinking radius and stop mattering."""
    P = np.column_stack([pdf_pts, np.ones(len(pdf_pts))])
    for r in radii:
        for _ in range(30):
            ok, idx, _ = _line_dist(A, pdf_pts, roads, r)
            if ok.sum() < 100:
                break
            n = roads.normals[idx[ok]]
            q = roads.pts[idx[ok]]
            M = np.hstack([n[:, :1] * P[ok], n[:, 1:] * P[ok]])
            b = np.einsum("ij,ij->i", n, q)
            sol, *_ = np.linalg.lstsq(M, b, rcond=None)
            A_new = np.column_stack([sol[:3], sol[3:]])
            moved = np.abs(apply(A_new, pdf_pts[::50]) - apply(A, pdf_pts[::50])).max()
            A = A_new
            if moved < 0.05:
                break
    return A


def georeference(page, schools, roads):
    A0, anchors, anchor_resid = initial_fit(page, schools)
    pdf_pts = pdf_road_points(page)
    A = icp(A0, pdf_pts, roads)
    ok, _, perp = _line_dist(A, pdf_pts, roads, 25)
    return {
        "affine": A,
        "anchors": anchors,
        "anchor_rms_m": GROUND_M * float(np.sqrt(np.mean(anchor_resid**2))),
        "road_matched_pct": float(100 * ok.mean()),
        "road_median_m": GROUND_M * float(np.median(perp[ok])),
        "road_within_3m_pct": float(100 * (perp[ok] * GROUND_M < 3).mean()),
        "scale_m_per_pt": GROUND_M * float(math.sqrt(abs(np.linalg.det(A[:2])))),
    }
