"""Streets, alleys, house numbers and named places for the place-search file of a province pack.

Streets, alleys (ngõ, hẻm, kiệt), wards and villages come from OpenStreetMap, and so do some house numbers. Most house
numbers come from the street addresses of Overture's places: a shop at "49 Đường Trường Chinh" tells where number 49
is. Tables (next to p, f and meta of build_places.py):

  w(id, name)                 wards and communes ("Phường Thanh Xuân")
  s(id, name, w, c, lat, lon) one row per street and ward; c: the whole street, which can cross several wards
  g(n, a)                     FTS5 over s: street name with other spellings; ward and province
  h(c, n, t, lat, lon)        house numbers: n = 123, t = "123/45b"; lat, lon in 1e-5 degrees

Street names are folded as in build_places.py and lose a leading "đường" / "phố": see `street_key`.
"""
import collections
import re
import sqlite3

import numpy as np
import osmium
import shapely
from shapely import wkb

from build_places import fold, good_name

NOT_ROADS = {"proposed", "construction", "platform", "bus_stop", "razed", "abandoned", "services", "rest_area"}
PLACE_KEYS = ("amenity", "shop", "tourism", "leisure", "office", "healthcare", "historic", "aeroway", "craft", "place",
              "railway", "public_transport", "natural", "man_made", "building", "landuse")
# Kinds of OpenStreetMap objects whose name is not a place someone goes to.
NOT_PLACES = {("place", "country"), ("place", "state"), ("place", "sea"), ("place", "ocean"), ("place", "province"),
              ("public_transport", "stop_position"), ("railway", "rail"), ("railway", "switch")}
SAME_STREET = 0.006   # degrees, about 650 m: pieces of one name closer than this are one street
NEAR_STREET = 0.004   # an address belongs to a street of its name at most this far away


def street_key(name):
    """'Đường Nguyễn Trãi' -> 'nguyen trai'; 'Đ. 3/2' -> '3 thang 2'; 'QL.91' -> 'quoc lo 91'"""
    key = fold(name)
    key = re.sub(r"^(ql|qlo|quoc lo) ?(?=\d)", "quoc lo ", key)
    key = re.sub(r"^(tl|dt|tinh lo|duong tinh) ?(?=\d)", "tinh lo ", key)
    key = re.sub(r"^(duong|pho|dai lo|dl|d) (?=\S)", "", key)  # the app does the same to what is typed
    key = re.sub(r"^(\d\d?) (\d\d?)$", r"\1 thang \2", key)        # "3/2" is "3 tháng 2"
    return key.replace("cach mang thang tam", "cach mang thang 8")


def spellings(key, ref):
    """The search text of a street: its name and what else people type for it."""
    out = [key]
    if "cach mang thang" in key:
        out.append("cach mang thang tam 8 cmt8 cmt")
    for text in (key, street_key(ref or "")):
        m = re.match(r"(quoc|tinh) lo (\w+)", text)
        if m:
            short = {"quoc": ("ql",), "tinh": ("tl", "dt")}[m[1]]
            out.append(f"{m[1]} lo {m[2]} " + " ".join(f"{x} {x}{m[2]}" for x in short))
    return " ".join(dict.fromkeys(" ".join(out).split()))


def parse_address(addr):
    """'156-158 Phố Hoàng Văn Thái, P. 4' -> (156, '156', 'hoang van thai'); None when it has no house number."""
    addr = re.split(r"[,;(]|\s[-–]\s", addr.strip())[0]
    m = re.match(r"^(?:nhà\s+)?(?:số\s+(?:nhà\s+)?)?(\d{1,4})([a-zđ]?\d?)((?:/\d+[a-zđ]?)*)(?:\s*[-–]\s*\d+[a-zđ]?)?\s+(\S.*)$",
                 addr, re.I)
    if not m:
        return None
    number, letter, rest, street = m.groups()
    street = street_key(street)
    return (int(number), fold_number(str(int(number)) + letter + rest), street) if len(street) >= 2 else None


def fold_number(text):
    return re.sub(r"[^0-9a-z/]", "", text.lower().replace("đ", "d"))


class Union:
    def __init__(self, n):
        self.up = list(range(n))

    def find(self, i):
        while self.up[i] != i:
            self.up[i] = self.up[self.up[i]]
            i = self.up[i]
        return i

    def join(self, a, b):
        self.up[self.find(a)] = self.find(b)


class Addresses:
    def __init__(self, pbf, places):
        """`places`: rows (name, cat, conf, addr, lat, lon) of Overture."""
        self.read_wards(pbf)
        ways, numbers, self.places = self.read_osm(pbf)
        self.make_streets(ways)
        for name, cat, conf, addr, lat, lon in places:
            found = addr and parse_address(addr)
            if found:
                numbers.append((*found, lat, lon))
        self.place_numbers(numbers)

    # -- OpenStreetMap

    def read_wards(self, pbf):
        factory = osmium.geom.WKBFactory()
        level = osmium.filter.TagFilter(("admin_level", "6"))
        names, shapes = [], []
        for o in osmium.FileProcessor(pbf).with_areas(level).with_filter(level):
            if o.is_area() and not o.from_way() and o.tags.get("boundary") == "administrative" and \
                    re.match(r"^(Phường|Xã|Đặc khu) ", o.tags.get("name") or ""):
                names.append(o.tags["name"])
                shapes.append(wkb.loads(factory.create_multipolygon(o), hex=True))
        self.wards, self.ward_shapes, self.ward_tree = names, shapes, shapely.STRtree(shapes)
        print(f"{len(names)} wards and communes", flush=True)

    def ward_of(self, lat, lon):
        out = np.full(len(lat), -1)
        point, ward = self.ward_tree.query(shapely.points(lon, lat), predicate="within")
        out[point] = ward
        return out

    def read_osm(self, pbf):
        ways, numbers, places = [], [], []
        keys = osmium.filter.KeyFilter("highway", "addr:housenumber", *PLACE_KEYS)
        for o in osmium.FileProcessor(pbf).with_locations().with_filter(osmium.filter.EntityFilter(
                osmium.osm.NODE | osmium.osm.WAY)).with_filter(keys):
            tags = o.tags
            if o.is_way():
                points = [(n.lat, n.lon) for n in o.nodes if n.location.valid()]
                if not points:
                    continue
                road = tags.get("highway")
                if road:
                    name = tags.get("name")
                    if road not in NOT_ROADS and name and len(name) <= 80:
                        ways.append((name, tags.get("ref"), points))
                    continue
                lat = (min(p[0] for p in points) + max(p[0] for p in points)) / 2
                lon = (min(p[1] for p in points) + max(p[1] for p in points)) / 2
            else:
                lat, lon = o.location.lat, o.location.lon
            number, street, name = tags.get("addr:housenumber"), tags.get("addr:street"), tags.get("name")
            address = f"{number} {street}" if number and street else ""
            found = address and parse_address(address)
            if found:
                numbers.append((*found, lat, lon))
            if name and good_name(name):
                kind = next(((k, tags[k]) for k in PLACE_KEYS if k in tags), None)
                if kind and kind not in NOT_PLACES:
                    places.append((name.strip(), kind[1] if kind[1] != "yes" else kind[0], 0.8, address[:120], lat, lon))
        print(f"OpenStreetMap: {len(ways)} named road pieces, {len(numbers)} house numbers, {len(places)} named places", flush=True)
        return ways, numbers, places

    # -- Streets

    def make_streets(self, ways):
        """Points about 100 m apart on every street; those of one name that are close together are one street."""
        owner, lats, lons, keys = [], [], [], []
        for i, (name, _, points) in enumerate(ways):
            keys.append(street_key(name))
            last = None
            for j, (lat, lon) in enumerate(points):
                if last is None or j == len(points) - 1 or abs(lat - last[0]) + abs(lon - last[1]) > 0.001:
                    last = (lat, lon)
                    owner.append(i)
                    lats.append(lat)
                    lons.append(lon)
        owner, lats, lons = np.array(owner), np.array(lats), np.array(lons)
        wards = self.ward_of(lats, lons)

        union = Union(len(ways))
        self.cells = collections.defaultdict(list)  # (street key, cell) -> its points
        for i in range(len(owner)):
            self.cells[(keys[owner[i]], int(lats[i] / SAME_STREET), int(lons[i] / SAME_STREET))].append(i)
        for (key, y, x), here in self.cells.items():
            for i in here[1:]:
                union.join(owner[i], owner[here[0]])
            for dy, dx in ((0, 1), (1, -1), (1, 0), (1, 1)):
                there = self.cells.get((key, y + dy, x + dx))
                if there:
                    union.join(owner[there[0]], owner[here[0]])

        groups = collections.defaultdict(list)
        self.point_street = [union.find(o) for o in owner]
        for i in range(len(owner)):
            if wards[i] >= 0:
                groups[(self.point_street[i], wards[i])].append(i)
        self.streets = []  # name, search text, ward, street, lat, lon
        for (street, ward), points in groups.items():
            lat, lon = lats[points], lons[points]
            middle = points[int(np.argmin((lat - lat.mean()) ** 2 + (lon - lon.mean()) ** 2))]
            names = collections.Counter(ways[owner[i]][0] for i in points)
            way = ways[owner[middle]]
            name = names.most_common(1)[0][0]
            self.streets.append((name, spellings(street_key(name), way[1]), int(ward), street, float(lats[middle]), float(lons[middle])))
        self.lats, self.lons = lats, lons
        print(f"{len(self.streets)} streets and alleys (one per ward), {len({s[3] for s in self.streets})} in all", flush=True)

    def street_near(self, words, lat, lon):
        """The street named by the first words ('hoang dieu phuong 6' is on 'hoang dieu') that is close to the point."""
        y, x = int(lat / SAME_STREET), int(lon / SAME_STREET)
        for n in range(len(words), 0, -1):
            key = " ".join(words[:n])
            if n == 1 and len(words) > 1 and len(key) < 4:
                break
            best = None
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    for i in self.cells.get((key, y + dy, x + dx), ()):
                        d = (self.lats[i] - lat) ** 2 + (self.lons[i] - lon) ** 2
                        if d < NEAR_STREET ** 2 and (best is None or d < best[0]):
                            best = (d, self.point_street[i])
            if best:
                return best[1]
        return None

    def place_numbers(self, numbers):
        found = collections.defaultdict(list)
        for n, text, street, lat, lon in numbers:
            owner = self.street_near(street.split(), lat, lon)
            if owner is not None:
                found[(owner, n, text)].append((lat, lon))
        # Several places at one number: the one in the middle of them, so one badly placed shop does not matter.
        self.numbers = []
        for (street, n, text), at in found.items():
            lat, lon = np.median([p[0] for p in at]), np.median([p[1] for p in at])
            self.numbers.append((street, n, text, float(lat), float(lon)))
        print(f"{len(numbers)} addresses with a house number, {sum(map(len, found.values()))} on a known street, "
              f"{len(self.numbers)} different", flush=True)

    # -- Output

    def new_places(self, overture):
        """OpenStreetMap's named places that Overture does not have (same name within about 150 m), and the wards."""
        have = set()
        for name, _, _, _, lat, lon in overture:
            have.add((fold(name), int(lat / 0.0015), int(lon / 0.0015)))
        out = []
        for p in self.places:
            key, y, x = fold(p[0]), int(p[4] / 0.0015), int(p[5] / 0.0015)
            if key and not any((key, y + dy, x + dx) in have for dy in (-1, 0, 1) for dx in (-1, 0, 1)):
                have.add((key, y, x))
                out.append(p)
        for name, shape in zip(self.wards, self.ward_shapes):
            at = shape.representative_point()
            out.append((name, "ward", 1.0, "", at.y, at.x))
        return out

    def write(self, path, geom, province_words):
        """Adds the streets and house numbers inside `geom` to a place-search file."""
        if not hasattr(self, "street_at"):
            self.street_at = np.array([(s[5], s[4]) for s in self.streets])
            self.number_at = np.array([(n[4], n[3]) for n in self.numbers])
        streets = [self.streets[i] for i in np.nonzero(shapely.contains_xy(geom, *self.street_at.T))[0]]
        streets.sort(key=lambda s: (round(s[4], 1), round(s[5], 1)))
        numbers = [self.numbers[i] for i in np.nonzero(shapely.contains_xy(geom, *self.number_at.T))[0]]
        ids = {c: i for i, c in enumerate(dict.fromkeys(s[3] for s in streets), 1)}
        db = sqlite3.connect(path)
        db.executescript("""
            CREATE TABLE w (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE s (id INTEGER PRIMARY KEY, name TEXT NOT NULL, w INTEGER, c INTEGER, lat REAL, lon REAL);
            CREATE VIRTUAL TABLE g USING fts5(n, a, content='', tokenize='unicode61');
            CREATE TABLE h (c INTEGER, n INTEGER, t TEXT, lat INTEGER, lon INTEGER, PRIMARY KEY (c, n, t)) WITHOUT ROWID;
        """)
        for ward in sorted({s[2] for s in streets}):
            db.execute("INSERT INTO w VALUES (?, ?)", (ward, self.wards[ward]))
        area = " ".join(fold(x) for x in province_words)
        for i, (name, text, ward, c, lat, lon) in enumerate(streets, 1):
            db.execute("INSERT INTO s VALUES (?,?,?,?,?,?)", (i, name, ward, ids[c], round(lat, 5), round(lon, 5)))
            db.execute("INSERT INTO g(rowid, n, a) VALUES (?,?,?)", (i, text, f"{fold(self.wards[ward])} {area}"))
        rows = [(ids[c], n, t, round(lat * 1e5), round(lon * 1e5)) for c, n, t, lat, lon in numbers if c in ids]
        db.executemany("INSERT INTO h VALUES (?,?,?,?,?)", sorted(rows))
        db.executemany("INSERT INTO meta VALUES (?, ?)", [("streets", str(len(streets))), ("numbers", str(len(rows)))])
        db.execute("INSERT INTO g(g) VALUES ('optimize')")
        db.commit()
        db.execute("VACUUM")
        db.close()
        return len(streets), len(rows)
