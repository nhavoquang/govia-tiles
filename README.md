# GoVia Offline Data (Vietnam)

Pre-built Valhalla routing tiles and place-search files for GoVia (motorbike & car), made by
`.github/workflows/build-vietnam-tiles.yml` every 3 months or by hand.

| What | Where | Used by |
|---|---|---|
| 3 regions: `vietnam-north/central/south.tar`, `places-*.sqlite`, `manifest.json` | release `offline-tiles-latest` | app versions before the province packs; keep publishing them |
| 34 provinces/cities: `<id>.tar`, and `main-roads.tar` | one release per build, `provinces-<version>` (the last 3 are kept) | newer apps |
| `provinces.json`, the catalogue of the packs | release `offline-tiles-latest` | newer apps |

## Province packs

The list is the 34 provinces and cities since 1 July 2025 (`scripts/provinces.py`), with borders from OpenStreetMap
(`data/provinces.geojson`, made by `scripts/make_boundaries.py`).

Valhalla keeps roads in square tiles. The country is built **once** and cut: a province gets every tile that has a
junction in it, so a tile on a border is in both neighbours' packs. The app joins the tiles of all installed packs into
one network, and routes cross borders. Tiles of different versions must never be joined. `main-roads.tar` holds the
main-road tiles (levels 0 and 1) of the whole country, for trips through provinces that are not downloaded.

Each pack also has `places.sqlite.gz`, its search file: places (Overture, and those only OpenStreetMap has), streets and
alleys with their ward (OpenStreetMap), and house numbers (OpenStreetMap, and the street addresses of Overture's
places). See `scripts/build_addresses.py`. House numbers are as good as those sources: most houses without a shop are
missing, and the app then shows the nearest number it knows.

With gaps between the installed tiles, Valhalla needs `loki.use_connectivity = false`; otherwise it refuses routes
between tiles that do not touch.

Try it: `python scripts/build_provinces.py valhalla_tiles.tar out --version 1 --base-url http://x --only ha-noi,bac-ninh`
(`--places-dir` with the `places-*.sqlite` files adds the place search, and `--osm vietnam-latest.osm.pbf` the streets
and house numbers).

Data: © OpenStreetMap contributors (ODbL); places © Overture Maps Foundation.
