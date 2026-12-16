#!/usr/bin/env python3
"""Cuts one whole-country Valhalla tile set into download packs: one per province/city, plus the main roads.

Valhalla stores roads in square tiles on three levels: 0 (4 degrees: motorways, national roads), 1 (1 degree:
secondary and tertiary roads) and 2 (0.25 degrees, about 27 km: every street and alley). Tiles refer to each other by
tile number, so packs cut from ONE build join again into one road network: two neighbouring provinces give routes
across their border. Tiles of different builds must never be mixed. That is why the country is built once and cut,
and not built province by province.

  <id>.tar      every tile that has a junction in the province (border tiles are in both neighbours' packs),
                each one gzipped on its own: 2/000/581/466.gph.gz; and places.sqlite.gz, the search file:
                places, streets, alleys and house numbers (build_places.py, build_addresses.py)
  main-roads.tar  all level 0 and 1 tiles of the country: routes between provinces that do not touch
  provinces.json  the catalogue: names, sizes, URLs and the tiles of every pack

Tile numbers in provinces.json are level + (tile << 3), as in Valhalla's own index.bin.

Usage: build_provinces.py TILES.tar OUT_DIR --version 2026.12.16 --base-url URL 
                          [--places-dir DIR] [--osm vietnam-latest.osm.pbf] [--only id,id]
"""
import argparse
import datetime
import glob
import gzip
import io
import json
import os
import re
import sqlite3
import struct
import sys
import tarfile

import numpy as np
import shapely
from shapely.geometry import shape

from provinces import REGIONS

HEADER = 272          # sizeof(GraphTileHeader), Valhalla 3.x
NODE = 32             # sizeof(NodeInfo)
SCHEMA = 1


def load_provinces():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "provinces.geojson")
    out = []
    for f in json.load(open(path, encoding="utf-8"))["features"]:
        geom = shape(f["geometry"])
        shapely.prepare(geom)
        out.append((f["properties"], geom))
    return out


def tile_number(name):
    """'2/000/581/466.gph' -> level + (tile << 3)"""
    level, rest = name[:-4].split("/", 1)
    return int(level) | int(rest.replace("/", "")) << 3


def junctions(data, name):
    """lon, lat of every junction (graph node) of a tile."""
    base_lon, base_lat = struct.unpack_from("<2f", data, 8)
    count = struct.unpack_from("<Q", data, 40)[0] & (2 ** 21 - 1)
    word = np.frombuffer(data, "<u8", count * NODE // 8, HEADER).reshape(-1, NODE // 8)[:, 0]
    lat = base_lat + (word & np.uint64(2 ** 22 - 1)) * 1e-6
    lon = base_lon + ((word >> np.uint64(26)) & np.uint64(2 ** 22 - 1)) * 1e-6
    size = (4.0, 1.0, 0.25)[int(name[0])]
    if count and (lat.max() > base_lat + size + 1e-3 or lon.max() > base_lon + size + 1e-3):
        sys.exit(f"{name}: junctions outside the tile; has Valhalla's tile format changed?")
    return lon, lat


def read_places(places_dir):
    """Every place of the three regional files once (the regions overlap), and their Overture release."""
    rows, release = {}, None
    for path in sorted(glob.glob(os.path.join(places_dir, "places-*.sqlite"))):
        db = sqlite3.connect(path)
        release = db.execute("SELECT v FROM meta WHERE k = 'release'").fetchone()[0]
        for name, cat, conf, addr, lat, lon in db.execute("SELECT name, cat, conf, addr, lat, lon FROM p"):
            rows[(name, lat, lon)] = (name, cat, conf, addr, lat, lon)
        db.close()
    if not rows:
        sys.exit(f"no places-*.sqlite in {places_dir}")
    return list(rows.values()), release


def add(tar, name, data):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tiles")
    ap.add_argument("out")
    ap.add_argument("--version", required=True)
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--places-dir")
    ap.add_argument("--osm", help="OpenStreetMap data, for streets and house numbers (needs --places-dir)")
    ap.add_argument("--only", help="write only these packs (for a trial run); the catalogue then has only them")
    a = ap.parse_args()
    if not re.fullmatch(r"[0-9.]+", a.version):
        sys.exit("version: digits and dots only")
    os.makedirs(a.out, exist_ok=True)
    provinces = load_provinces()
    only = set(a.only.split(",")) if a.only else None
    if only and only - {p["id"] for p, _ in provinces}:
        sys.exit("--only: unknown id")

    # Which tiles each province needs, and every tile gzipped once (border tiles go into several packs).
    src = tarfile.open(a.tiles)
    need = {p["id"]: [] for p, _ in provinces}
    main_roads, raw, members, builds = [], {}, {}, set()
    for m in src:
        name = m.name[2:] if m.name.startswith("./") else m.name
        if not re.fullmatch(r"[012](/\d{3})+\.gph", name):
            continue
        data = src.extractfile(m).read()
        builds.add(struct.unpack_from("<Q", data, 32)[0])
        raw[name], members[name] = len(data), m
        if name[0] in "01":
            main_roads.append(name)
        lon, lat = junctions(data, name)
        box = shapely.box(lon.min(), lat.min(), lon.max(), lat.max()) if len(lon) else None
        for p, geom in provinces:
            if box is not None and geom.intersects(box) and shapely.contains_xy(geom, lon, lat).any():
                need[p["id"]].append(name)
    if len(builds) != 1:
        sys.exit(f"tiles come from {len(builds)} different builds")
    empty = [pid for pid, names in need.items() if not names]
    if empty:
        sys.exit(f"no roads found in {empty}")

    zipped = {}

    def packed(name):
        if name not in zipped:
            zipped[name] = gzip.compress(src.extractfile(members[name]).read(), 9, mtime=0)
        return zipped[name]

    places, places_release = read_places(a.places_dir) if a.places_dir else ([], None)
    if places:
        import build_places
        plon = np.array([p[5] for p in places])
        plat = np.array([p[4] for p in places])
        if a.osm:
            from build_addresses import Addresses
            addresses = Addresses(a.osm, places)
            places += addresses.new_places(places)
            print(f"{len(places) - len(plon)} places added from OpenStreetMap", flush=True)
            plon = np.array([p[5] for p in places])
            plat = np.array([p[4] for p in places])

    entries = []
    for p, geom in provinces:
        pid = p["id"]
        if only and pid not in only:
            continue
        path = os.path.join(a.out, f"{pid}.tar")
        places_bytes = count = streets = numbers = 0
        with tarfile.open(path, "w", format=tarfile.USTAR_FORMAT) as tar:
            for name in need[pid]:
                add(tar, name + ".gz", packed(name))
            if places:
                inside = np.nonzero(shapely.contains_xy(geom, plon, plat))[0]
                db = os.path.join(a.out, f"{pid}.sqlite.tmp")
                build_places.write(db, [places[i] for i in inside], places_release)
                if a.osm:
                    streets, numbers = addresses.write(db, geom, [p["name"], *p["was"]])
                data = open(db, "rb").read()
                os.remove(db)
                places_bytes, count = len(data), len(inside)
                add(tar, "places.sqlite.gz", gzip.compress(data, 9, mtime=0))
        entries.append({"id": pid, "region": p["region"], "name": p["name"], "nameEn": p["nameEn"], "was": p["was"],
                        "url": f"{a.base_url}/{pid}.tar", "sizeBytes": os.path.getsize(path),
                        "tilesBytes": sum(raw[n] for n in need[pid]), "placesBytes": places_bytes, "places": count, "numbers": numbers,
                        "tiles": [tile_number(n) for n in need[pid]]})
        print(f"{pid:12} {entries[-1]['sizeBytes'] / 1e6:7.1f} MB to download, "
              f"{(entries[-1]['tilesBytes'] + places_bytes) / 1e6:7.1f} MB on the phone, "
              f"{len(need[pid])} tiles, {count} places, {streets} streets, {numbers} house numbers", flush=True)

    path = os.path.join(a.out, "main-roads.tar")
    with tarfile.open(path, "w", format=tarfile.USTAR_FORMAT) as tar:
        for name in main_roads:
            add(tar, name + ".gz", packed(name))
    catalogue = {
        "schema": SCHEMA,
        "version": a.version,
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "attribution": "Đường: © OpenStreetMap contributors (ODbL). Địa điểm: © Overture Maps Foundation",
        "placesRelease": places_release,
        "regions": [{"id": i, "name": n, "nameEn": e} for i, n, e in REGIONS],
        "mainRoads": {"url": f"{a.base_url}/main-roads.tar", "sizeBytes": os.path.getsize(path),
                      "tilesBytes": sum(raw[n] for n in main_roads), "tiles": [tile_number(n) for n in main_roads]},
        "provinces": entries,
    }
    print(f"main-roads   {catalogue['mainRoads']['sizeBytes'] / 1e6:7.1f} MB to download, "
          f"{catalogue['mainRoads']['tilesBytes'] / 1e6:7.1f} MB on the phone, {len(main_roads)} tiles")
    with open(os.path.join(a.out, "provinces.json"), "w", encoding="utf-8") as fh:
        json.dump(catalogue, fh, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
