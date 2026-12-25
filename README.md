# pano2gpx

[![AI:W WRITE](https://img.shields.io/badge/AI-WRITE-grey?style=flat&logoSize=auto&labelColor=13171f)](https://0rwx.com)
![license: WTFPL](https://img.shields.io/badge/license-WTFPL-green)
![python: 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)

Export **GPX** tracks from **Panoramax** GeoParquet dump sequences (collections)
— one GPX file per sequence, points ordered by image timestamp.

No HTTP API is called: the Parquet dump is queried directly in SQL via
[DuckDB](https://duckdb.org), locally or remotely (HTTP range queries, only the
useful parts of the file are read).

French documentation: [README_FR.md](README_FR.md) ·
Implementation details: [AGENTS.md](AGENTS.md).

*This tool has been purely vibe-coded with opencode and qwen4, that's why the best license is WTFPL.*

## Installation

```bash
uv sync
```

The project requires Python ≥ 3.12. Then run `uv run pano2gpx --help`.

## Data source

- Official GeoParquet dump: <https://api.panoramax.xyz/data/geoparquet/panoramax.parquet>
  (weekly export, ~27 GB, STAC schema in beta).
- You can also provide a locally downloaded `.parquet` file
  (`--source path/to/file.parquet`).
- Dump license: **Licence Ouverte 2.0 / CC-BY**; photos **CC BY-SA** (check the per-image
  `license` field). Attribution remains the user's responsibility when
  redistributing exported tracks.

> **Network note**: to query the dump remotely, DuckDB downloads its `httpfs`
> extension from duckdb.org (first use only). This is not the Panoramax API.

## Usage

```bash
# Inspect the dump schema and show sample rows
uv run pano2gpx inspect --source https://api.panoramax.xyz/data/geoparquet/panoramax.parquet

# List sequences in an area (bbox west,south,east,north)
uv run pano2gpx list --source … --bbox 2.30 48.83 2.38 48.89

# Export sequences by an author, filtered by date
uv run pano2gpx export --source … --author my_account --since 2024-06-01 --until 2024-07-01 --output-dir out/

# Export "bike" sequences
uv run pano2gpx export --source … --transport bike --output-dir out/

# Export only tracks at least 5 km long (cumulative great-circle length)
uv run pano2gpx export --source … --bbox 2.30 48.83 2.38 48.89 --min-length 5000 --output-dir out/

# Anonymize start and end points: trim the first and last 500 m of each track
# (each cut randomly jittered by ±25%)
uv run pano2gpx export --source … --bbox 2.30 48.83 2.38 48.89 --anonymize 500 --output-dir out/

# Discover available semantic tags (expensive query)
uv run pano2gpx tags --source … --bbox 2.30 48.83 2.38 48.89
```

### Filters (shared by `list`, `export` and `tags`)

| Option | Description |
| --- | --- |
| `--bbox W S E N` | bounding box (decimal longitudes/latitudes) |
| `--collection ID` | sequence identifier(s) (repeatable, OR) |
| `--instance NAME` | Panoramax instance name (repeatable, OR) |
| `--since` / `--until` | capture date/time bounds (ISO 8601, inclusive) |
| `--author NAME` | Panoramax account that authored the images (repeatable, OR) |
| `--transport MODE` | semantic `transport` tag: `car`, `bike`, `walk`, … (repeatable, OR) |
| `--min-length METERS` | minimum track length in meters — `list` and `export` only |
| `--anonymize METERS` | trim the first and last METERS meters of each track to anonymize start/end points (±25% random jitter of METERS per end) — `export` only |

### GPX output

One file per sequence, named `{start_timestamp}_{collection}.gpx` (the prefix
is the sequence start time, ISO 8601 in UTC, second precision). Minimal GPX
1.1: only the timestamped track, `trkpt` with latitude/longitude and capture
time. Images without geometry or timestamp are dropped and counted in the
log. `--min-photos N` skips sequences with fewer than N points.

`list` displays the length of each track ("length" column). `--min-length METERS`
skips sequences whose track is shorter than METERS meters: the length is computed
as the sum of great-circle distances between consecutive points (haversine
formula, WGS84 radius), in timestamp order.

### Anonymization (`--anonymize METERS`, `export` only)

To hide the exact start and end points of a track, `--anonymize METERS` removes
the first and last METERS meters of each sequence. Each cut is randomly jittered
by ±25% **of the requested METERS value** (not of the track length), independently
for each end, so the trimmed length is not exactly METERS meters. Whole points are
dropped (no interpolation), tracks with fewer than two points are left unchanged,
and sequences entirely consumed by the trim are skipped and reported in the log.
Anonymization runs **before** the other export filters: `--min-length` and
`--min-photos` apply to the *trimmed* track. The file name prefix reflects the
*trimmed* start time.

## Caveats

- **Author**: this is the *Panoramax account* name (`providers` column), not the
  EXIF author — the dump contains no EXIF data.
- **Transport**: sparse semantic tag (~5 M images out of ~125 M, Dec 2026);
  most sequences have none. The tag is usually carried at sequence level; if it
  only covers part of a sequence, only the matching points are exported.
- The `providers`/`semantics` columns are not spatially sorted: author/transport-
  only filters scan more of the file than a bbox filter (still HTTP ranges, no
  full download).

## Development

```bash
uv run pytest        # tests
uv run ruff check .  # lint
```

See [AGENTS.md](AGENTS.md) for implementation details and contributor guidance.

## License

The code is released under the **WTFPL** (Do What The F\*ck You Want To Public
License) — see [LICENSE.txt](LICENSE.txt).

Note: this applies to the *code only*. The data processed by the tool comes
from the Panoramax GeoParquet dump, which remains under its own licenses
(dump: Licence Ouverte 2.0; photos: CC BY-SA) — see the "Data source" section
above.