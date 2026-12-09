"""One-off: Natural Earth 1:110m land polygons -> a compact SVG path for the site's world map.

Projection: equirectangular, 1000 px wide, latitude 75°N..56°S (Antarctica and the far north cut off).
Run once; the result scripts/assets/land_110m.path is committed, so the site build needs no download.
"""
import json
from pathlib import Path

import requests

URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_land.geojson"
W, TOP, BOTTOM = 1000, 75, -56
K = W / 360


def xy(lon, lat):
    return (lon + 180) * K, (TOP - max(min(lat, TOP), BOTTOM)) * K


def ring(pts):
    out, last = [], None
    for lon, lat in pts:
        p = tuple(round(v, 1) for v in xy(lon, lat))
        if p != last:
            out.append(p)
            last = p
    if len(out) < 4 or all(y >= (TOP - BOTTOM) * K - 0.1 for _, y in out):
        return ""
    return "M" + "L".join(f"{x:g},{y:g}" for x, y in out) + "Z"


def main():
    gj = requests.get(URL, timeout=60, headers={"User-Agent": "HorizonForge-site-builder"}).json()
    parts = []
    for f in gj["features"]:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in polys:
            parts.append(ring(poly[0]))
    path = "".join(p for p in parts if p)
    out = Path(__file__).parent / "assets" / "land_110m.path"
    out.write_text(path, encoding="utf-8")
    print(f"{out}: {len(path) / 1024:.0f} KB, height {(TOP - BOTTOM) * K:.0f}px")


if __name__ == "__main__":
    main()
