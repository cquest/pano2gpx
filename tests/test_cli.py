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


def test_export_anonymize(parquet_path: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "gpx"
    argv = [
        "export", "--source", str(parquet_path),
        "--output-dir", str(out_dir), "--anonymize", "1000",
    ]
    assert main(argv) == 0
    # collA (~4.0 km) and collC (~31.4 km) lose their first and last point
    # (cuts of 750–1250 m always exceed one segment at either end); collB
    # has a single point and is left untouched. File name prefixes reflect
    # the trimmed tracks.
    assert sorted(p.name for p in out_dir.glob("*.gpx")) == [
        "2024-01-01T10-05-00Z_collA.gpx",
        "2024-02-01T12-00-00Z_collB.gpx",
        "2024-03-01T08-05-00Z_collC.gpx",
    ]
    root = ET.fromstring(
        (out_dir / "2024-01-01T10-05-00Z_collA.gpx").read_text(encoding="utf-8")
    )
    points = root.findall(".//gpx:trkpt", NS)
    assert len(points) == 1
    assert points[0].get("lat") == "48.85" and points[0].get("lon") == "2.35"
    (time_el,) = root.findall(".//gpx:trkpt/gpx:time", NS)
    assert time_el.text.startswith("2024-01-01T10:05")


def test_export_anonymize_fully_consumed(parquet_path: Path, tmp_path: Path, capsys) -> None:
    out_dir = tmp_path / "gpx"
    argv = [
        "export", "--source", str(parquet_path),
        "--output-dir", str(out_dir), "--anonymize", "100000",
    ]
    assert main(argv) == 0
    # collA (~4 km) and collC (~31 km) are fully consumed; collB (single
    # point) cannot be trimmed and is still exported.
    assert [p.name for p in out_dir.glob("*.gpx")] == ["2024-02-01T12-00-00Z_collB.gpx"]
    captured = capsys.readouterr()
    assert captured.err.count("fully consumed by anonymization") == 2
    assert "2 sequence(s) skipped" in captured.out


def test_export_anonymize_negative(parquet_path: Path, tmp_path: Path, capsys) -> None:
    argv = [
        "export", "--source", str(parquet_path),
        "--output-dir", str(tmp_path / "gpx"), "--anonymize", "-100",
    ]
    assert main(argv) == 1
    assert "--anonymize must be >= 0" in capsys.readouterr().err


def test_export_anonymize_applied_before_min_photos(
    parquet_path: Path, tmp_path: Path, capsys
) -> None:
    # --min-photos applies to the trimmed track: every fixture track ends up
    # with a single point after --anonymize 1000 (each cut consumes one whole
    # segment, since segments are longer than the max jitter of 1250 m), so
    # all three sequences are dropped and nothing is exported. Under the old
    # ordering (filters first), collA and collC would have passed with 3
    # points and been exported.
    out_dir = tmp_path / "gpx"
    argv = [
        "export", "--source", str(parquet_path),
        "--output-dir", str(out_dir), "--anonymize", "1000", "--min-photos", "2",
    ]
    assert main(argv) == 0
    assert [p.name for p in out_dir.glob("*.gpx")] == []
    captured = capsys.readouterr()
    assert "3 sequence(s) skipped" in captured.out
    assert captured.err.count("1 point(s) < minimum 2") == 3


def test_export_anonymize_applied_before_min_length(
    parquet_path: Path, tmp_path: Path, capsys
) -> None:
    # --min-length applies to the trimmed track: every track is trimmed to a
    # single point (length 0 m), so all three fail --min-length 5000. Under
    # the old ordering (filters first), collA (~4 km) and collC (~31 km)
    # would have passed and been exported.
    out_dir = tmp_path / "gpx"
    argv = [
        "export", "--source", str(parquet_path),
        "--output-dir", str(out_dir), "--anonymize", "1000", "--min-length", "5000",
    ]
    assert main(argv) == 0
    assert [p.name for p in out_dir.glob("*.gpx")] == []
    captured = capsys.readouterr()
    assert "3 sequence(s) skipped" in captured.out
    assert captured.err.count("track 0 m < minimum 5.0 km") == 3


def test_tags(parquet_path: Path, capsys) -> None:
    assert main(["tags", "--source", str(parquet_path)]) == 0
    out = capsys.readouterr().out
    assert "transport" in out
    assert "bike" in out and "car" in out