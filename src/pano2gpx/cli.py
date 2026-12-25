"""pano2gpx command-line interface."""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from pano2gpx import __version__
from pano2gpx.gpx import write_gpx
from pano2gpx.sequences import anonymize_track, iter_sequences
from pano2gpx.source import (
    DUMP_URL,
    REQUIRED_COLUMNS,
    Filters,
    connect,
    describe_schema,
    iter_rows,
    sample_rows,
    sequence_query,
    tag_stats,
)


def parse_datetime(value: str) -> datetime:
    """Parse an ISO 8601 date; a naive date is assumed to be UTC."""
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def format_length(meters: float) -> str:
    """Format a length for display: meters or kilometers."""
    if meters >= 1000:
        return f"{meters / 1000:.1f} km"
    return f"{meters:.0f} m"


def add_source_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--source",
        default=DUMP_URL,
        metavar="URL|FILE",
        help=(
            "GeoParquet dump: remote URL (HTTP range queries) or local "
            f".parquet file. Default: {DUMP_URL}"
        ),
    )


def add_filter_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--bbox",
        nargs=4,
        type=float,
        metavar=("W", "S", "E", "N"),
        help="bounding box: west south east north (decimal degrees)",
    )
    parser.add_argument(
        "--collection",
        action="append",
        default=[],
        metavar="ID",
        help="sequence identifier (repeatable, OR)",
    )
    parser.add_argument(
        "--instance",
        action="append",
        default=[],
        metavar="NAME",
        help="Panoramax instance name (repeatable, OR)",
    )
    parser.add_argument(
        "--since",
        type=parse_datetime,
        metavar="DATE",
        help="minimum capture date/time, ISO 8601 (inclusive)",
    )
    parser.add_argument(
        "--until",
        type=parse_datetime,
        metavar="DATE",
        help="maximum capture date/time, ISO 8601 (inclusive)",
    )
    parser.add_argument(
        "--author",
        action="append",
        default=[],
        metavar="NAME",
        help="Panoramax account that authored the images (repeatable, OR)",
    )
    parser.add_argument(
        "--transport",
        action="append",
        default=[],
        metavar="MODE",
        help="semantic transport tag: car, bike, walk, … (repeatable, OR)",
    )


def add_min_length_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--min-length",
        type=float,
        default=None,
        metavar="METERS",
        help=(
            "skip sequences whose track is shorter than METERS meters "
            "(cumulative great-circle length of points)"
        ),
    )


def filters_from_args(args: argparse.Namespace) -> Filters:
    bbox = tuple(args.bbox) if args.bbox else None  # type: ignore[assignment]
    return Filters(
        bbox=bbox,  # type: ignore[arg-type]
        collections=list(args.collection),
        instances=list(args.instance),
        since=args.since,
        until=args.until,
        authors=list(args.author),
        transports=list(args.transport),
    )


def cmd_inspect(args: argparse.Namespace) -> int:
    con = connect(args.source)
    schema = describe_schema(con, args.source)
    print(f"Source: {args.source}")
    print(f"Columns ({len(schema)}):")
    for name, col_type in schema.items():
        marker = "" if name in REQUIRED_COLUMNS else "  (not used by pano2gpx)"
        print(f"  {name}: {col_type}{marker}")
    missing = sorted(REQUIRED_COLUMNS - set(schema))
    if missing:
        print(f"⚠ missing expected columns: {', '.join(missing)}", file=sys.stderr)
    else:
        print("✓ all expected columns are present")
    print(f"\nSample ({args.sample} rows):")
    for row in sample_rows(con, args.source, limit=args.sample):
        collection, instance, author, ts, lat, lon = row
        print(f"  {collection} | {instance} | {author} | {ts} | {lat}, {lon}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    con = connect(args.source)
    sql, params = sequence_query(args.source, filters_from_args(args))
    count = 0
    header = (
        f"{'collection':<38} {'instance':<12} {'author':<16} "
        f"{'transport':<10} {'n':>6} {'length':>9}  start → end"
    )
    print(header)
    for sequence in iter_sequences(iter_rows(con, sql, params)):
        if args.min_length is not None and sequence.length_m < args.min_length:
            continue
        first = sequence.first_time
        last = sequence.last_time
        span = f"{first} → {last}" if first and last else "(no valid point)"
        print(
            f"{sequence.collection:<38} {(sequence.instance or '-'):<12} "
            f"{(sequence.author or '-'):<16} {(sequence.transport or '-'):<10} "
            f"{len(sequence.points):>6} {format_length(sequence.length_m):>9}  {span}"
        )
        count += 1
        if args.limit is not None and count >= args.limit:
            break
    print(f"\n{count} sequence(s)")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    if args.anonymize is not None and args.anonymize < 0:
        raise ValueError("--anonymize must be >= 0")
    con = connect(args.source)
    sql, params = sequence_query(args.source, filters_from_args(args))
    output_dir = Path(args.output_dir)
    written = 0
    skipped_sequences = 0
    skipped_points = 0
    for sequence in iter_sequences(iter_rows(con, sql, params)):
        # Anonymization runs first: --min-length and --min-photos then apply
        # to the trimmed track.
        if args.anonymize is not None:
            trimmed = anonymize_track(sequence.points, args.anonymize)
            if not trimmed:
                skipped_sequences += 1
                print(
                    f"skipped: {sequence.collection} "
                    f"(track fully consumed by anonymization)",
                    file=sys.stderr,
                )
                continue
            sequence.points = trimmed
        if args.min_length is not None and sequence.length_m < args.min_length:
            skipped_sequences += 1
            print(
                f"skipped: {sequence.collection} "
                f"(track {format_length(sequence.length_m)} < minimum "
                f"{format_length(args.min_length)})",
                file=sys.stderr,
            )
            continue
        if len(sequence.points) < args.min_photos:
            skipped_sequences += 1
            print(
                f"skipped: {sequence.collection} "
                f"({len(sequence.points)} point(s) < minimum {args.min_photos})",
                file=sys.stderr,
            )
            continue
        path = write_gpx(sequence, output_dir)
        written += 1
        skipped_points += sequence.skipped
        print(
            f"wrote: {path.name} ({len(sequence.points)} points"
            + (f", {sequence.skipped} dropped" if sequence.skipped else "")
            + ")"
        )
    print(
        f"\n{written} GPX file(s) in {output_dir}; "
        f"{skipped_sequences} sequence(s) skipped, "
        f"{skipped_points} image(s) dropped (missing geometry/date)."
    )
    return 0


def cmd_tags(args: argparse.Namespace) -> int:
    con = connect(args.source)
    print("Counting semantic tags (expensive query)…", file=sys.stderr)
    stats = tag_stats(con, args.source, filters_from_args(args), limit=args.limit)
    if not stats:
        print("No tag found (are the filters too strict?)")
        return 0
    print(f"{'tag':<40} {'value':<24} {'count':>12}")
    for tag, val, n in stats:
        print(f"{tag:<40} {(val or '-'):<24} {n:>12}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pano2gpx",
        description=(
            "Export sequences (collections) from the Panoramax GeoParquet dump "
            "as GPX files, one file per sequence, ordered by capture timestamp."
        ),
    )
    parser.add_argument("--version", action="version", version=f"pano2gpx {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_inspect = subparsers.add_parser(
        "inspect", help="show the dump schema and sample rows"
    )
    add_source_option(p_inspect)
    p_inspect.add_argument("--sample", type=int, default=5, metavar="N", help="sample rows")
    p_inspect.set_defaults(func=cmd_inspect)

    p_list = subparsers.add_parser("list", help="list sequences matching the filters")
    add_source_option(p_list)
    add_filter_options(p_list)
    add_min_length_option(p_list)
    p_list.add_argument("--limit", type=int, metavar="N", help="maximum number of sequences")
    p_list.set_defaults(func=cmd_list)

    p_export = subparsers.add_parser("export", help="export one GPX file per sequence")
    add_source_option(p_export)
    add_filter_options(p_export)
    add_min_length_option(p_export)
    p_export.add_argument("--output-dir", required=True, metavar="DIR", help="output directory")
    p_export.add_argument(
        "--min-photos",
        type=int,
        default=1,
        metavar="N",
        help="skip sequences with fewer than N points (default: 1)",
    )
    p_export.add_argument(
        "--anonymize",
        type=float,
        default=None,
        metavar="METERS",
        help=(
            "anonymize start and end: drop the first and last METERS meters "
            "of each track, each cut jittered randomly by ±25%% of METERS "
            "(points are dropped whole; --min-length/--min-photos then apply "
            "to the trimmed track; file name prefix reflects the trimmed "
            "track)"
        ),
    )
    p_export.set_defaults(func=cmd_export)

    p_tags = subparsers.add_parser(
        "tags", help="list semantic tags present (key, value, count)"
    )
    add_source_option(p_tags)
    add_filter_options(p_tags)
    p_tags.add_argument("--limit", type=int, default=50, metavar="N", help="number of tags shown")
    p_tags.set_defaults(func=cmd_tags)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except duckdb.Error as exc:
        print(f"DuckDB error: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())