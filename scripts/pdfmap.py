"""Read attendance-area polygons out of LWSD's ArcGIS Pro map PDFs.

Polygons come back in PDF page coordinates (points, y down). Georeferencing
lives in georef.py.
"""
import re
from dataclasses import dataclass, field

import pymupdf
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from shapely.validation import make_valid

WHITE = (1.0, 1.0, 1.0)
CURVE_STEPS = 8


def _color_key(c):
    return tuple(round(v, 3) for v in c)


def _bezier(p0, p1, p2, p3, steps=CURVE_STEPS):
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1 - t
        x = mt**3 * p0.x + 3 * mt**2 * t * p1.x + 3 * mt * t**2 * p2.x + t**3 * p3.x
        y = mt**3 * p0.y + 3 * mt**2 * t * p1.y + 3 * mt * t**2 * p2.y + t**3 * p3.y
        pts.append((x, y))
    return pts


def _rings(items):
    """Split a PyMuPDF drawing's items into closed rings of (x, y) points."""
    rings, cur, last = [], [], None
    for it in items:
        op = it[0]
        if op == "re":
            r = it[1]
            rings.append([(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)])
            last = None
            continue
        if op == "qu":
            q = it[1]
            rings.append([(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)])
            last = None
            continue
        start = it[1]
        if last is None or abs(start.x - last.x) > 1e-3 or abs(start.y - last.y) > 1e-3:
            if len(cur) >= 3:
                rings.append(cur)
            cur = [(start.x, start.y)]
        if op == "l":
            cur.append((it[2].x, it[2].y))
            last = it[2]
        elif op == "c":
            cur.extend(_bezier(it[1], it[2], it[3], it[4]))
            last = it[4]
    if len(cur) >= 3:
        rings.append(cur)
    return rings


def _drawing_geom(d):
    geom = None
    for ring in _rings(d["items"]):
        poly = make_valid(Polygon(ring))
        if poly.is_empty:
            continue
        # Even-odd is the common case for ArcGIS exports with holes; nonzero
        # paths here never nest, so symmetric difference handles both.
        geom = poly if geom is None else geom.symmetric_difference(poly)
    return geom


MIN_AREA_PT2 = 50  # a few hundred square metres; real enclaves are far larger


def _clean(geom):
    """Drop the hairline gaps ArcGIS leaves between the tiles of one zone."""
    parts = []
    for p in getattr(make_valid(geom), "geoms", [geom]):
        if p.geom_type != "Polygon" or p.area < MIN_AREA_PT2:
            continue
        holes = [h for h in p.interiors if Polygon(h).area >= MIN_AREA_PT2]
        parts.append(Polygon(p.exterior, holes))
    return unary_union(parts)


@dataclass
class MapPage:
    path: str
    title: str
    width: float
    height: float
    legend: dict  # color key -> school name
    zones: dict = field(default_factory=dict)  # school name -> shapely geometry (page coords)
    words: list = field(default_factory=list)
    drawings: list = field(default_factory=list)


def _legend(page, drawings, words):
    """Match legend swatches to the "<Name> ES" labels to their right."""
    labels = []
    lines = {}
    for w in words:
        key = (w[5], w[6])  # block, line
        lines.setdefault(key, []).append(w)
    for ws in lines.values():
        text = " ".join(w[4] for w in ws)
        if re.fullmatch(r"[A-Z][\w.' ]* ES", text):
            x0 = min(w[0] for w in ws)
            y0 = min(w[1] for w in ws)
            y1 = max(w[3] for w in ws)
            labels.append((text, x0, (y0 + y1) / 2))

    # School labels on the map itself also match; legend entries sit in
    # columns (one or two) where several labels share the same left edge.
    columns = {}
    for lab in labels:
        columns.setdefault(round(lab[1]), []).append(lab)
    labels = [lab for col in columns.values() if len(col) >= 3 for lab in col]

    swatches = [
        d for d in drawings
        if d.get("fill") and d["fill"] != WHITE
        and 10 < d["rect"].width < 120 and 10 < d["rect"].height < 80
    ]
    legend = {}
    for text, x0, ymid in labels:
        best, best_dist = None, 1e9
        for s in swatches:
            r = s["rect"]
            if r.x1 > x0 + 2 or x0 - r.x1 > 80:
                continue
            dist = abs((r.y0 + r.y1) / 2 - ymid)
            if dist < best_dist:
                best, best_dist = s, dist
        if best is not None and best_dist < 15:
            legend[_color_key(best["fill"])] = (text, best["rect"])
    return legend


def read_map(path):
    doc = pymupdf.open(path)
    page = doc[0]
    drawings = page.get_drawings()
    words = page.get_text("words")
    title = " ".join(page.get_text().split("\n")[0].split())

    legend = _legend(page, drawings, words)
    swatch_rects = [r for _, r in legend.values()]

    pieces = {}
    for d in drawings:
        if not d.get("fill"):
            continue
        key = _color_key(d["fill"])
        if key not in legend:
            continue
        if any(d["rect"] == r for r in swatch_rects):
            continue
        g = _drawing_geom(d)
        if g is not None and not g.is_empty:
            pieces.setdefault(legend[key][0], []).append(g)

    zones = {name: _clean(unary_union(gs)) for name, gs in pieces.items()}
    return MapPage(
        path=path,
        title=title,
        width=page.rect.width,
        height=page.rect.height,
        legend={k: v[0] for k, v in legend.items()},
        zones=zones,
        words=words,
        drawings=drawings,
    )
