# AGENTS.md

Implementation details for anyone (human or agent) working on pano2gpx.
User documentation lives in `README.md` (English) and `README_FR.md` (French).

## Hard constraints

- **No Panoramax HTTP API calls without the user's explicit agreement.** The
  tool must only read the GeoParquet dump: remote HTTP range queries via DuckDB
  `httpfs`, or a local `.parquet` file.
- Keep all dump access centralized in `src/pano2gpx/source.py`: the STAC
  GeoParquet schema is in beta and may evolve. `inspect` verifies that the
  expected columns are present at runtime.

## Licensing

- Project code: **WTFPL** (full text in `LICENSE.txt`; declared as SPDX
  `WTFPL` with `license-files` in `pyproject.toml`).
- The dump data licenses are **not** affected: the GeoParquet dump is
  Licence Ouverte 2.0 and the photos are CC BY-SA. Attribution obligations
  for exported tracks remain with the user. Never conflate the two.

## Architecture

```
src/pano2gpx/
├── cli.py         # argparse CLI: inspect / list / export / tags subcommands
├── source.py      # DuckDB connection + ALL SQL (filters, queries, tag stats)
├── sequences.py   # streaming grouping of rows into ordered Sequences
└── gpx.py         # minimal GPX 1.1 generation + atomic file writing
tests/
└── conftest.py    # synthetic Parquet fixture (DuckDB-built, STAC-like schema)
```

Data flow: `sequence_query` (SQL, `ORDER BY collection, datetime`) →
`iter_rows` (batched fetch) → `iter_sequences` (one sequence in memory at a
time) → `write_gpx` (one file per sequence).

## Data model facts (verified on the real dump, Dec 2026)

- The `collection` column is the sequence identifier (Panoramax: "collections
  (sequences), items (pictures)").
- Each image's `bbox` struct is exactly its point geometry (verified against
  the WKB `geometry`): `bbox.xmin` = longitude, `bbox.ymin` = latitude. The SQL
  therefore projects `bbox.xmin/ymin` instead of parsing WKB.
- Collection identifiers are globally unique across instances (verified on a
  Paris bbox sample): grouping by `collection` alone is sufficient.
- Author = first provider name (`providers[1].name`), i.e. the Panoramax
  account. The dump contains no EXIF data.
- Transport mode = semantic tag with key `transport` (values: `car`, `bike`,
  `walk`, plus rarer `e-bike`, `horse`, `train`, `bus`), stored in each item's
  `semantics` array. Such tags are sparse (~5 M of ~125 M images).
- Track length is not stored anywhere: `Sequence.length_m` computes it from
  points (see design decisions below).

## Design decisions and gotchas

- **DuckDB 2.x lambda syntax**: use `lambda s: ...`, NOT the deprecated arrow
  syntax `s -> ...` (raises BinderException on DuckDB 2.0+).
- Multi-value filters (collections, instances, authors, transports) are ORed;
  transport clauses are grouped inside a single parenthesized `(c1 OR c2)`
  clause (an earlier bug combined them with AND).
- Streaming: `iter_sequences` materializes one sequence at a time (memory-safe
  for huge exports); points are re-sorted by timestamp inside each sequence
  (project requirement: a sequence is ordered by image timestamp).
- `--min-length` cannot be expressed in SQL: it is applied after grouping via
  `Sequence.length_m` (haversine through `gpxpy.geo`, WGS84 radius 6378137 m →
  1° of latitude ≈ 111 319.49 m).
- GPX output is minimal by user choice: GPX 1.1, one track/segment, `trkpt`
  with `lat`/`lon`/`time` only — no `<metadata>`, no track name. gpxpy hardcodes
  its own `creator` attribute; it is replaced by regex with `pano2gpx`.
- GPX writes are atomic (`.tmp` file + `Path.replace`).
- Naive datetimes are assumed UTC (`cli.parse_datetime`, `gpx.utc_datetime`).
- Output file names: `{start_timestamp}_{collection}.gpx`, where the start
  timestamp is the sequence's first valid point in ISO 8601 UTC with second
  precision and `:` replaced by `-` (file-system safe); `safe_filename`
  sanitizes the collection ID. Sequences without a valid point fall back to
  `{collection}.gpx` (no prefix).
- Anonymization (`export --anonymize METERS`, `sequences.anonymize_track`):
  trims the first and last METERS meters of each track to hide exact start/end
  points. Each end is jittered independently by ±25% **of the requested METERS
  value** (not of the track length) (`ANONYMIZE_JITTER = 0.25`, `rng.uniform`);
  whole points are dropped (no interpolation). Applied BEFORE the
  `--min-length`/`--min-photos` filters — which therefore evaluate the trimmed
  track — and BEFORE `write_gpx`, by mutating `sequence.points`: the file name
  prefix reflects the trimmed start time. Tracks with fewer than two points are
  unchanged; tracks fully consumed by the trim are skipped with a `fully
  consumed by anonymization` log line. Negative values are rejected (rc 1).

## Known upstream issues

- April 2026: collection-level semantic tags added after upload were not synced
  to the meta-catalog (missing from the Parquet dump); fixed in May 2026 after
  a full re-crawl of the IGN and OSM-fr instances. Current exports are OK, but
  keep this in mind when tags seem missing.
- `providers` struct field drift: the official docs describe `role` (string)
  while some community examples use `roles` (list). `AUTHOR_EXPR` relies on
  position 1 only, which is stable across both variants.
- Semantic tag values are open/community-defined (prefixes `osm|`, `wd|`,
  qualifier syntax). The `tags` subcommand discovers what is present in the
  dump (expensive query: it scans `semantics`).

## Development workflow

- Tooling: **uv + ruff + pytest**. `uv sync` to install; `uv run pytest` and
  `uv run ruff check .` to validate (line length 100, rules E/F/I/UP/B/SIM).
- Tests run against a synthetic Parquet fixture (`tests/conftest.py`) built
  with DuckDB, mirroring the STAC schema: 9 rows across 3 collections covering
  valid points, missing date/geometry, empty/NULL providers, transport tags.
- CLI tests assert on exact user-facing strings — update them whenever output
  messages change.
- The codebase is English-only. `README_FR.md` is the French translation of
  `README.md`: the English README is authoritative — update it first, then
  systematically mirror every change into `README_FR.md` (same sections, same
  order, nothing French-only).
- Remote smoke tests against the real dump are allowed (user-agreed) but must
  stay targeted: bbox filters, small limits, no full-table scans.
