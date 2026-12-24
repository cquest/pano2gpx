"""Generation of minimal GPX 1.1 files (timestamped track only)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import gpxpy.gpx

from pano2gpx.sequences import Sequence

_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
# gpxpy imposes its own ``creator`` (attribute required by the GPX 1.1 schema);
# we replace it with the project's one.
_CREATOR_RE = re.compile(r'creator="[^"]*"')


def utc_datetime(dt: datetime) -> datetime:
    """Normalize a date to UTC (naive => UTC, aware => conversion)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def format_time(dt: datetime) -> str:
    """ISO 8601 UTC format expected by GPX (e.g. ``2024-01-01T10:00:00+00:00``)."""
    return utc_datetime(dt).isoformat()


def safe_filename(collection: str) -> str:
    """Safe file name derived from the collection identifier."""
    name = _UNSAFE_FILENAME_RE.sub("_", collection).strip("._")
    return name or "sequence"


def filename_prefix(sequence: Sequence) -> str:
    """Sequence start timestamp as a file-name prefix: ISO 8601 in UTC with
    second precision, ``:`` replaced by ``-`` for file-system safety (e.g.
    ``2024-01-01T10-00-00Z``). Empty when the sequence has no valid point."""
    first = sequence.first_time
    if first is None:
        return ""
    return utc_datetime(first).strftime("%Y-%m-%dT%H-%M-%SZ")


def gpx_filename(sequence: Sequence) -> str:
    """Output file name: ``{start_timestamp}_{collection}.gpx``, falling back
    to ``{collection}.gpx`` when the sequence has no valid point."""
    name = safe_filename(sequence.collection)
    prefix = filename_prefix(sequence)
    return f"{prefix}_{name}.gpx" if prefix else f"{name}.gpx"


def sequence_to_gpx(sequence: Sequence) -> gpxpy.gpx.GPX:
    """Build the GPX object of a sequence: a single segment, timestamped points."""
    gpx = gpxpy.gpx.GPX()
    track = gpxpy.gpx.GPXTrack()
    segment = gpxpy.gpx.GPXTrackSegment()
    for point in sequence.points:
        gpx_point = gpxpy.gpx.GPXTrackPoint(point.lat, point.lon)
        gpx_point.time = utc_datetime(point.time)
        segment.points.append(gpx_point)
    track.segments.append(segment)
    gpx.tracks.append(track)
    return gpx


def gpx_to_xml(sequence: Sequence) -> str:
    """Serialize the sequence into a minimal GPX 1.1 document."""
    gpx = sequence_to_gpx(sequence)
    xml = gpx.to_xml(version="1.1")
    return _CREATOR_RE.sub('creator="pano2gpx"', xml, count=1)


def write_gpx(sequence: Sequence, output_dir: Path) -> Path:
    """Write the sequence GPX into ``output_dir`` atomically.

    Returns the path of the written file.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / gpx_filename(sequence)
    xml = gpx_to_xml(sequence)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(xml, encoding="utf-8")
    tmp_path.replace(path)
    return path