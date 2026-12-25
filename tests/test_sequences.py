"""Tests of the grouping of images into sequences."""

from __future__ import annotations

import random
from datetime import UTC, datetime

import pytest

from pano2gpx.sequences import (
    Point,
    Sequence,
    anonymize_track,
    iter_sequences,
    jitter_meters,
    trim_track,
)


def row(
    collection: str,
    ts: datetime | None,
    lon: float | None,
    lat: float | None,
    instance: str | None = None,
    author: str | None = None,
    transport: str | None = None,
) -> tuple:
    return (collection, instance, author, transport, ts, lon, lat)


def ts(hour: int) -> datetime:
    return datetime(2024, 1, 1, hour, tzinfo=UTC)


def test_empty() -> None:
    assert list(iter_sequences([])) == []


def test_grouping_and_order() -> None:
    rows = [
        row("collA", ts(10), 2.35, 48.85, "inst1", "alice", "bike"),
        row("collA", ts(11), 2.36, 48.86, "inst1", "alice", "bike"),
        row("collB", ts(12), 5.0, 43.0, "inst2", "bob", "car"),
    ]
    sequences = list(iter_sequences(rows))
    assert [s.collection for s in sequences] == ["collA", "collB"]
    assert [p.time for p in sequences[0].points] == [ts(10), ts(11)]
    assert sequences[0].instance == "inst1"
    assert sequences[0].author == "alice"
    assert sequences[0].transport == "bike"
    assert sequences[1].points[0] == Point(43.0, 5.0, ts(12))


def test_points_sorted_by_datetime() -> None:
    rows = [
        row("collA", ts(12), 1.0, 1.0),
        row("collA", ts(10), 2.0, 2.0),
        row("collA", ts(11), 3.0, 3.0),
    ]
    (sequence,) = iter_sequences(rows)
    assert [p.lon for p in sequence.points] == [2.0, 3.0, 1.0]
    assert sequence.first_time == ts(10)
    assert sequence.last_time == ts(12)


def test_invalid_rows_dropped() -> None:
    rows = [
        row("collA", None, 1.0, 1.0),  # no timestamp
        row("collA", ts(10), None, 1.0),  # no geometry
        row("collA", ts(11), 2.0, 2.0),  # valid
    ]
    (sequence,) = iter_sequences(rows)
    assert len(sequence.points) == 1
    assert sequence.skipped == 2


def test_metadata_first_non_null_value() -> None:
    rows = [
        row("collA", ts(10), 1.0, 1.0, None, None, None),
        row("collA", ts(11), 1.0, 1.0, "inst1", "alice", "bike"),
    ]
    (sequence,) = iter_sequences(rows)
    assert sequence.instance == "inst1"
    assert sequence.author == "alice"
    assert sequence.transport == "bike"


def test_empty_collection_ignored() -> None:
    rows = [row("", ts(10), 1.0, 1.0), row(None, ts(10), 1.0, 1.0)]
    assert list(iter_sequences(rows)) == []


def test_sequence_without_points() -> None:
    rows = [row("collA", None, None, None)]
    (sequence,) = iter_sequences(rows)
    assert sequence.points == []
    assert sequence.first_time is None
    assert sequence.last_time is None


def test_length_zero_without_points() -> None:
    assert Sequence(collection="x").length_m == 0.0
    assert Sequence(collection="x", points=[Point(48.85, 2.35, ts(10))]).length_m == 0.0


def test_length_one_degree_of_latitude() -> None:
    # One degree of latitude along a meridian ≈ 111.32 km (WGS84 radius,
    # value returned by gpxpy.geo.haversine_distance).
    rows = [row("collA", ts(10), 0.0, 0.0), row("collA", ts(11), 0.0, 1.0)]
    (sequence,) = iter_sequences(rows)
    assert sequence.length_m == pytest.approx(111_319.49, rel=1e-3)


def test_length_sum_of_segments() -> None:
    # Three points aligned on a meridian: two half-degree segments whose
    # sum equals one degree (additivity of great-circle arcs).
    rows = [
        row("collA", ts(10), 0.0, 0.0),
        row("collA", ts(11), 0.0, 0.5),
        row("collA", ts(12), 0.0, 1.0),
    ]
    (sequence,) = iter_sequences(rows)
    assert sequence.length_m == pytest.approx(111_319.49, rel=1e-2)


def meridian_points(count: int) -> list[Point]:
    """Points along a meridian, one degree of latitude apart (~111.32 km)."""
    return [Point(lat=float(i), lon=0.0, time=ts(i)) for i in range(count)]


def test_jitter_stays_within_25_percent() -> None:
    rng = random.Random(42)
    for _ in range(200):
        value = jitter_meters(1000.0, rng)
        assert 750.0 <= value <= 1250.0


def test_trim_track_drops_whole_points() -> None:
    points = meridian_points(5)
    # 150 km from the front: one segment (111.32 km) is not enough, two are.
    assert trim_track(points, 150_000, 0) == points[2:]
    # 150 km from the back: same, from the end.
    assert trim_track(points, 0, 150_000) == points[:3]
    # Both ends: exactly one point remains in the middle.
    assert trim_track(points, 150_000, 150_000) == points[2:3]


def test_trim_track_no_cut_without_distance() -> None:
    points = meridian_points(3)
    assert trim_track(points, 0, 0) == points


def test_trim_track_fully_consumed() -> None:
    points = meridian_points(3)  # total ~222.6 km
    assert trim_track(points, 500_000, 0) == []
    assert trim_track(points, 0, 500_000) == []
    assert trim_track(points, 500_000, 500_000) == []


def test_trim_track_single_point_unchanged() -> None:
    points = meridian_points(1)
    assert trim_track(points, 1000, 1000) == points


def test_anonymize_track_deterministic_with_seed() -> None:
    points = meridian_points(6)
    first = anonymize_track(points, 150_000, random.Random(7))
    second = anonymize_track(points, 150_000, random.Random(7))
    assert first == second
    # Jitter in [112.5, 187.5] km: two segments (~222.6 km) are always
    # needed at either end, so exactly two points are removed at each end.
    assert first == points[2:4]