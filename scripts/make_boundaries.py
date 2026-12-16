#!/usr/bin/env python3
"""Writes data/provinces.geojson: the borders of the 34 provinces/cities, taken from OpenStreetMap (admin_level=4),
and data/provinces-app.json: names and rougher borders (about 1 km), copied into GoVia iOS as GoVia/provinces.json so
the app can list the provinces and tell which one the rider is in without a connection. The app never draws them.

Run by hand when borders change, and look at the result before committing it; the release workflow only reads the
committed file, so a broken border in OpenStreetMap cannot break a release.

Usage: make_boundaries.py vietnam-latest.osm.pbf [OUT.geojson]      (needs: pip install osmium shapely)
"""
import json
import os
import re
import sys

import osmium
import shapely
from shapely import wkb
from shapely.ops import polygonize

from provinces import PROVINCES, REGIONS

SIMPLIFY = 0.002      # degrees, about 200 m
SIMPLIFY_APP = 0.01   # about 1 km


def bare(name):
    return re.sub(r"^(Tỉnh|Thành phố|TP\.)\s+", "", name).strip()


def closed_rings(pbf, rel_id):
    """A border whose far-away parts are cut off in the extract (the Trường Sa islands of Khánh Hòa lie outside
    Geofabrik's Vietnam box) cannot be put together as a whole: the rings that are complete, as polygons."""
    ways = set()
    for rel in osmium.FileProcessor(pbf, osmium.osm.RELATION).with_filter(osmium.filter.IdFilter([rel_id])):
        ways = {m.ref for m in rel.members if m.type == "w" and m.role != "inner"}
    lines = []
    for way in osmium.FileProcessor(pbf).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)) \
            .with_filter(osmium.filter.IdFilter(ways)):
        lines.append(shapely.LineString([(n.lon, n.lat) for n in way.nodes if n.location.valid()]))
    return shapely.union_all(list(polygonize(lines)))


def main():
    pbf = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "..", "data", "provinces.geojson")
    factory = osmium.geom.WKBFactory()
    found = {}
    fp = osmium.FileProcessor(pbf).with_areas(osmium.filter.TagFilter(("admin_level", "4"))) \
        .with_filter(osmium.filter.TagFilter(("admin_level", "4")))
    for o in fp:
        if not o.is_area() or o.from_way() or o.tags.get("boundary") != "administrative":
            continue
        if not (o.tags.get("ISO3166-2") or "").startswith("VN-"):
            continue
        found[bare(o.tags["name"])] = wkb.loads(factory.create_multipolygon(o), hex=True)
    wanted = {bare(name): (pid, region, name, name_en, was) for pid, region, name, name_en, was in PROVINCES}
    missing = set(wanted) - set(found)
    if missing:
        for rel in osmium.FileProcessor(pbf, osmium.osm.RELATION) \
                .with_filter(osmium.filter.TagFilter(("admin_level", "4"))):
            name = bare(rel.tags.get("name") or "")
            if name in missing and (rel.tags.get("ISO3166-2") or "").startswith("VN-"):
                print(f"{name}: border not complete in the extract, keeping its closed rings")
                found[name] = closed_rings(pbf, rel.id)
    if set(found) != set(wanted):
        sys.exit(f"borders do not match the list: missing {set(wanted) - set(found)}, unknown {set(found) - set(wanted)}")
    # Simplified together, so neighbours keep one common border without gaps.
    names = list(wanted)
    simple = shapely.coverage_simplify([found[n] for n in names], SIMPLIFY)
    features = []
    for n, geom in zip(names, simple):
        pid, region, name, name_en, was = wanted[n]
        features.append({"type": "Feature",
                         "properties": {"id": pid, "region": region, "name": name, "nameEn": name_en, "was": was},
                         "geometry": json.loads(shapely.to_geojson(shapely.set_precision(geom, 0.0001)))})
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('{"type": "FeatureCollection", "attribution": "© OpenStreetMap contributors (ODbL)", "features": [\n')
        fh.write(",\n".join(json.dumps(f, ensure_ascii=False, separators=(",", ":")) for f in features))
        fh.write("\n]}\n")
    print(f"{len(features)} provinces, {os.path.getsize(out)} bytes")

    app = []
    for f, geom in zip(features, shapely.coverage_simplify(list(simple), SIMPLIFY_APP)):
        rings = []  # outer rings only, [lon, lat, lon, lat, ...]; tiny islands and holes do not matter here
        for part in getattr(geom, "geoms", [geom]):
            if part.area > 0.0005:
                rings.append([round(v, 3) for xy in part.exterior.coords[:-1] for v in xy])
        app.append({**f["properties"], "rings": rings})
    path = os.path.join(os.path.dirname(out), "provinces-app.json")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"regions": [{"id": i, "name": n, "nameEn": e} for i, n, e in REGIONS], "provinces": app},
                  fh, ensure_ascii=False, separators=(",", ":"))
    print(f"app list: {os.path.getsize(path)} bytes")


if __name__ == "__main__":
    main()
