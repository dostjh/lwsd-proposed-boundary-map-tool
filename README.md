# LWSD Boundary Lookup

An unofficial address lookup for the Lake Washington School District's
[December 2026 draft realignment scenarios](https://www.lwsd.org/realignment/december-2026-open-house-scenarios).
Enter an address and see the elementary, middle and high school it is assigned
to today and under draft Scenarios A, B and C.

Not affiliated with LWSD. The scenarios are drafts, and results near a boundary
line can be wrong, so confirm with the district's own maps.

## How it works

The district publishes its scenario maps as PDFs exported from ArcGIS Pro. They
are vector files, so the boundaries can be recovered exactly instead of traced:

1. **Extract** (`scripts/pdfmap.py`): each filled shape whose color matches a
   legend swatch becomes part of that school's zone. Each zone's pieces are
   merged, and the hairline gaps between pieces are filled.
2. **Georeference** (`scripts/georef.py`): the PDFs carry no coordinates.
   School labels give a rough fit to OpenStreetMap school locations. Point-to-line
   ICP then matches the map's ~30k street segments against OSM streets. The
   layouts are in Web Mercator, so an affine fit there is exact. Streets match
   to a median of about 1 m.
3. **Build** (`scripts/build.py`): writes `site/data/boundaries.geojson` and
   copies `data/feeders.json`. Feeders are elementary → middle → high,
   transcribed by hand from the scenario description PDFs.

Checks in the build:

- Neighboring feeder-area maps meet edge to edge, with no overlaps over 1 acre.
- Every scenario covers the same ~43,900 acres, give or take 5.
- All 29 elementary schools' OSM locations fall inside their own current zone.

The web page (`site/index.html`) is static. It geocodes with the US Census
geocoder (JSONP), falls back to Nominatim, and runs point-in-polygon in the browser.

## Rebuild

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python scripts/fetch.py    # LWSD PDFs + OSM extracts into data/ (~60 MB, gitignored)
.venv/Scripts/python scripts/build.py    # writes site/data/, prints fit quality
```

If the district posts revised scenarios, update the URLs in `scripts/fetch.py`,
delete the old PDFs, rerun both scripts, and update `data/feeders.json` from
the new descriptions.

## Run locally

```sh
cd site && python -m http.server 8000
```

Then open http://localhost:8000. Any static host works (GitHub Pages, Netlify, etc.).
`?q=<address>` runs a lookup on load, so you can share a result as a link.
