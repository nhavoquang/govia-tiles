#!/usr/bin/env python3
"""Builds the offline place-search files for GoVia (one SQLite file per region).

Source: Overture Maps "places" (shops, cafés, restaurants, offices, schools...). Overture merges Meta, Microsoft,
Foursquare and others; all of it may be used in an app with attribution (CDLA-Permissive-2.0, Apache-2.0, CC0).
OpenStreetMap places stay with Photon/Nominatim in the app, so these files only add what those miss.

Only places Overture is fairly sure of are kept (confidence >= 0.6, inside Vietnam, not closed, sensible name), and a
place listed twice (same name within about 50 m) is kept once. Each file has:
  p(id, name, addr, cat, lat, lon, conf)  one row per place
  f(n, a)                                 FTS5 index: name, street address; lower case, without Vietnamese accents
Overture's district/ward field (locality) is often wrong in Vietnam, so only the street address is kept.
  meta(k, v)                              release, build date, attribution

Usage: build_places.py OUT_DIR [--release 2026-11-18.0] [--bbox minLon,minLat,maxLon,maxLat --name test]
"""
import argparse
import datetime
import json
import os
import re
import sqlite3
import sys
import unicodedata
import urllib.request

import duckdb

REGIONS = {  # the same overlapping boxes as the routing tiles (minLon, minLat, maxLon, maxLat)
    "north": (102.0, 19.2, 109.6, 23.6),
    "central": (102.0, 11.5, 109.6, 20.0),
    "south": (102.0, 8.3, 109.6, 12.6),
}
VN = (102.0, 8.3, 109.6, 23.6)
MIN_CONF = 0.6
ATTRIBUTION = "Overture Maps Foundation (Meta, Microsoft, Foursquare, AllThePlaces...): CDLA-Permissive-2.0, Apache-2.0, CC0-1.0"


def latest_release():
    url = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/?list-type=2&prefix=release/&delimiter=/"
    text = urllib.request.urlopen(url, timeout=60).read().decode()
    releases = sorted(re.findall(r"<Prefix>release/([^<]+)/</Prefix>", text))
    if not releases:
        sys.exit("no Overture release found")
    return releases[-1]


def fold(s):
    """Lower case without accents; đ -> d (not a combining accent, so NFD alone keeps it)."""
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", s)).strip()


def good_name(name):
    if not name or not (2 <= len(name) <= 80):
        return False
    low = name.lower()
    if "http" in low or "www." in low or ".com" in low:
        return False
    if re.fullmatch(r"[\d\s.+()-]+", name):  # a phone number or a bare house number
        return False
    return True


def fetch(release, bbox):
    x0, y0, x1, y1 = bbox
    c = duckdb.connect()
    c.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
    src = (f"read_parquet('s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*', "
           "hive_partitioning=1)")
    return c.execute(f"""
        SELECT names."primary", basic_category, confidence, addresses[1].freeform,
               (bbox.ymin + bbox.ymax) / 2, (bbox.xmin + bbox.xmax) / 2
        FROM {src}
        WHERE bbox.xmin BETWEEN {x0} AND {x1} AND bbox.ymin BETWEEN {y0} AND {y1}
          AND confidence >= {MIN_CONF}
          AND addresses[1].country = 'VN'
          AND coalesce(operating_status, 'open') = 'open'
          AND names."primary" IS NOT NULL
    """).fetchall()


def clean(rows):
    """Drops bad names and keeps one row per (name, ~50 m cell): the most confident."""
    best = {}
    for name, cat, conf, addr, lat, lon in rows:
        name = name.strip()
        if not good_name(name):
            continue
        addr = (addr or "").strip()
        if len(addr) > 120 or addr.lower() in name.lower():
            addr = ""
        key = (fold(name), round(lat * 2000), round(lon * 2000))
        if key not in best or conf > best[key][2]:
            best[key] = (name, cat or "", conf, addr, lat, lon)
    return list(best.values())


def write(path, places, release):
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    db.executescript("""
        PRAGMA page_size = 4096;
        CREATE TABLE p (id INTEGER PRIMARY KEY, name TEXT NOT NULL, addr TEXT, cat TEXT, lat REAL, lon REAL, conf REAL);
        CREATE VIRTUAL TABLE f USING fts5(n, a, content='', tokenize='unicode61');
        CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
    """)
    places.sort(key=lambda p: (round(p[4], 1), round(p[5], 1)))  # nearby places close together on disk
    for i, (name, cat, conf, addr, lat, lon) in enumerate(places, 1):
        db.execute("INSERT INTO p VALUES (?,?,?,?,?,?,?)", (i, name, addr, cat, round(lat, 6), round(lon, 6), round(conf, 2)))
        db.execute("INSERT INTO f(rowid, n, a) VALUES (?, ?, ?)", (i, fold(name), fold(addr)))
    meta = {"release": release, "built": datetime.datetime.utcnow().strftime("%Y-%m-%d"),
            "count": str(len(places)), "attribution": ATTRIBUTION, "fold": "1", "schema": "2"}
    db.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
    db.execute("INSERT INTO f(f) VALUES ('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--release")
    ap.add_argument("--bbox")
    ap.add_argument("--name", default="test")
    a = ap.parse_args()
    release = a.release or latest_release()
    os.makedirs(a.out, exist_ok=True)
    if a.bbox:
        boxes = {a.name: tuple(float(v) for v in a.bbox.split(","))}
    else:
        boxes = REGIONS
    allbox = a.bbox and boxes[a.name] or VN
    print(f"Overture {release}: fetching places in {allbox}", flush=True)
    places = clean(fetch(release, allbox))
    print(f"{len(places)} places kept", flush=True)
    summary = {"release": release}
    for reg, (x0, y0, x1, y1) in boxes.items():
        mine = [p for p in places if y0 <= p[4] <= y1 and x0 <= p[5] <= x1]
        path = os.path.join(a.out, f"places-{reg}.sqlite")
        write(path, mine, release)
        summary[reg] = {"count": len(mine), "sizeBytes": os.path.getsize(path)}
        print(reg, summary[reg], flush=True)
    with open(os.path.join(a.out, "places-summary.json"), "w") as fh:
        json.dump(summary, fh)


if __name__ == "__main__":
    main()
