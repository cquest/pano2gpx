"""Tests of GPX generation."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

from pano2gpx.gpx import filename_prefix, format_time, gpx_filename, safe_filename, write_gpx
from pano2gpx.sequences import Point, Sequence

NS = {"gpx": "http://www.topografix.com/GPX/1/1"}


def make_sequence() -> Sequence:
    return Sequence(
        collection="550e8400-e29b-41d4-a716-446655440000",
        instance="inst1",
        author="alice",
        transport="bike",
        points=[
            Point(48.85, 2.35, datetime(2024, 1, 1, 10, 0, tzinfo=UTC)),
            Point(48.86, 2.36, datetime(2024, 1, 1, 10, 5, tzinfo=UTC)),
        ],
    )


def test_safe_filename() -> None:
    assert safe_filename("collA") == "collA"
    assert safe_filename("550e8400-e29b") == "550e8400-e29b"
    assert safe_filename("a/b c:d") == "a_b_c_d"
    assert safe_filename("") == "sequence"
    assert safe_filename("...") == "sequence"


def test_filename_prefix() -> None:
    # Start timestamp of the sequence, ISO 8601 UTC, filesystem-safe.
    assert filename_prefix(make_sequence()) == "2024-01-01T10-00-00Z"
    # No valid point => no prefix.
    assert filename_prefix(Sequence(collection="x")) == ""


def test_gpx_filename() -> None:
    assert (
        gpx_filename(make_sequence())
        == "2024-01-01T10-00-00Z_550e8400-e29b-41d4-a716-446655440000.gpx"
    )
    # Fallback without prefix when the sequence has no valid point.
    assert gpx_filename(Sequence(collection="x")) == "x.gpx"


def test_format_time_utc() -> None:
    naive = datetime(2024, 1, 1, 10, 0)
    assert format_time(naive) == "2024-01-01T10:00:00+00:00"
    aware = datetime(2024, 1, 1, 10, 0, tzinfo=UTC)
    assert format_time(aware) == "2024-01-01T10:00:00+00:00"


def test_write_gpx_valid(tmp_path: Path) -> None:
    sequence = make_sequence()
    path = write_gpx(sequence, tmp_path / "out")
    assert path.exists()
    assert path.name == "2024-01-01T10-00-00Z_550e8400-e29b-41d4-a716-446655440000.gpx"
    # atomic write: no leftover temporary file
    assert not list((tmp_path / "out").glob("*.tmp"))

    root = ET.fromstring(path.read_text(encoding="utf-8"))
    assert root.tag == f"{{{NS['gpx']}}}gpx"
    assert root.get("version") == "1.1"
    assert root.get("creator") == "pano2gpx"
    # minimal GPX: no <metadata> block, no track name
    assert root.find("gpx:metadata", NS) is None
    tracks = root.findall("gpx:trk", NS)
    assert len(tracks) == 1
    assert tracks[0].find("gpx:name", NS) is None

    points = root.findall(".//gpx:trkpt", NS)
    assert len(points) == 2
    assert points[0].get("lat") == "48.85"
    assert points[0].get("lon") == "2.35"
    assert points[1].get("lat") == "48.86"
    times = [t.text for t in root.findall(".//gpx:trkpt/gpx:time", NS)]
    assert times == ["2024-01-01T10:00:00Z", "2024-01-01T10:05:00Z"]


def test_write_gpx_empty_sequence(tmp_path: Path) -> None:
    sequence = Sequence(collection="empty", points=[])
    path = write_gpx(sequence, tmp_path)
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    assert root.findall(".//gpx:trkpt", NS) == []