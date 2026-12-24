"""End-to-end tests of the command line on the mini Parquet dump."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from pano2gpx.cli import main

NS = {"gpx": "http://www.topografix.com/GPX/1/1"}


def test_inspect(parquet_path: Path, capsys) -> None:
    assert main(["inspect", "--source", str(parquet_path)]) == 0
    out = capsys.readouterr().out
    assert "collA" in out
    assert "all expected columns are present" in out
    assert "alice" in out


def test_list(parquet_path: Path, capsys) -> None:
    assert main(["list", "--source", str(parquet_path)]) == 0
    out = capsys.readouterr().out
    assert "3 sequence(s)" in out
    assert "collA" in out and "collB" in out and "collC" in out
    # displayed metadata: author, transport, instance
    assert "alice" in out and "bob" in out
    assert "bike" in out and "car" in out


def test_list_with_filters_and_limit(parquet_path: Path, capsys) -> None:
    argv = ["list", "--source", str(parquet_path), "--author", "alice", "--limit", "5"]
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "collA" in out and "collC" in out
    assert "collB" not in out


def test_export_all(parquet_path: Path, tmp_path: Path, capsys) -> None:
    out_dir = tmp_path / "gpx"
    assert main(["export", "--source", str(parquet_path), "--output-dir", str(out_dir)]) == 0
    files = sorted(p.name for p in out_dir.glob("*.gpx"))
    assert files == [
        "2024-01-01T10-00-00Z_collA.gpx",
        "2024-02-01T12-00-00Z_collB.gpx",
        "2024-03-01T08-00-00Z_collC.gpx",
    ]

    # collA: 3 points, sorted by timestamp, with time
    root = ET.fromstring(
        (out_dir / "2024-01-01T10-00-00Z_collA.gpx").read_text(encoding="utf-8")
    )
    points = root.findall(".//gpx:trkpt", NS)
    assert len(points) == 3
    lons = [p.get("lon") for p in points]
    assert lons == ["2.36", "2.35", "2.37"]  # order 10:00, 10:05, 10:10
    times = [t.text for t in root.findall(".//gpx:trkpt/gpx:time", NS)]
    assert times[0].startswith("2024-01-01T10:00")

    # log: 1 image without date dropped for collA, 1 without geometry for collB
    log = capsys.readouterr().out
    assert "3 points" in log and "1 dropped" in log


def test_export_min_photos(parquet_path: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "gpx"
    argv = [
        "export", "--source", str(parquet_path),
        "--output-dir", str(out_dir), "--min-photos", "2",
    ]
    assert main(argv) == 0
    files = sorted(p.name for p in out_dir.glob("*.gpx"))
    # collB has only one valid point: skipped
    assert files == ["2024-01-01T10-00-00Z_collA.gpx", "2024-03-01T08-00-00Z_collC.gpx"]


def test_list_length_and_min_length(parquet_path: Path, capsys) -> None:
    # The "length" column is displayed.
    assert main(["list", "--source", str(parquet_path)]) == 0
    out = capsys.readouterr().out
    assert "length" in out
    # collA ≈ 4 km, collC ≈ 31 km, collB = 0 m (single point)
    assert "4." in out and "31." in out and "0 m" in out

    # Only tracks of at least 5 km are listed: collC only.
    capsys.readouterr()
    argv = ["list", "--source", str(parquet_path), "--min-length", "5000"]
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "collC" in out
    assert "collA" not in out and "collB" not in out
    assert "1 sequence(s)" in out


def test_export_min_length(parquet_path: Path, tmp_path: Path, capsys) -> None:
    out_dir = tmp_path / "gpx"
    argv = [
        "export", "--source", str(parquet_path),
        "--output-dir", str(out_dir), "--min-length", "5000",
    ]
    assert main(argv) == 0
    assert [p.name for p in out_dir.glob("*.gpx")] == ["2024-03-01T08-00-00Z_collC.gpx"]
    captured = capsys.readouterr()
    # collA (~4 km) and collB (0 m) are logged as skipped (stderr)
    assert "track 4." in captured.err
    assert "track 0 m" in captured.err
    assert "2 sequence(s) skipped" in captured.out


def test_export_filters(parquet_path: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "gpx"

    assert main(["export", "--source", str(parquet_path), "--author", "bob",
                 "--output-dir", str(out_dir)]) == 0
    assert [p.name for p in out_dir.glob("*.gpx")] == ["2024-02-01T12-00-00Z_collB.gpx"]

    other = tmp_path / "other"
    assert main(["export", "--source", str(parquet_path), "--transport", "bike",
                 "--output-dir", str(other)]) == 0
    assert [p.name for p in other.glob("*.gpx")] == ["2024-01-01T10-00-00Z_collA.gpx"]

    instance = tmp_path / "instance"
    assert main(["export", "--source", str(parquet_path), "--instance", "inst2",
                 "--output-dir", str(instance)]) == 0
    assert [p.name for p in instance.glob("*.gpx")] == ["2024-02-01T12-00-00Z_collB.gpx"]

    dates = tmp_path / "dates"
    assert main(["export", "--source", str(parquet_path),
                 "--since", "2024-02-01", "--until", "2024-02-28",
                 "--output-dir", str(dates)]) == 0
    assert [p.name for p in dates.glob("*.gpx")] == ["2024-02-01T12-00-00Z_collB.gpx"]


def test_export_invalid_bbox(parquet_path: Path, tmp_path: Path) -> None:
    argv = ["export", "--source", str(parquet_path), "--bbox", "5", "0", "1", "0",
            "--output-dir", str(tmp_path / "gpx")]
    assert main(argv) == 1


def test_tags(parquet_path: Path, capsys) -> None:
    assert main(["tags", "--source", str(parquet_path)]) == 0
    out = capsys.readouterr().out
    assert "transport" in out
    assert "bike" in out and "car" in out