"""Grouping of dump images into sequences (collections) ordered by timestamp."""

from __future__ import annotations

import random
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime

from gpxpy.geo import haversine_distance

#: Anonymization jitter: ±25 % applied independently to each cut distance.
ANONYMIZE_JITTER = 0.25


@dataclass
class Point:
    """A track point: position and capture instant."""

    lat: float
    lon: float
    time: datetime


@dataclass
class Sequence:
    """A Panoramax sequence: its ordered points and displayed metadata."""

    collection: str
    instance: str | None = None
    author: str | None = None
    transport: str | None = None
    points: list[Point] = field(default_factory=list)
    #: Dropped images (missing geometry or timestamp).
    skipped: int = 0

    @property
    def first_time(self) -> datetime | None:
        return self.points[0].time if self.points else None

    @property
    def last_time(self) -> datetime | None:
        return self.points[-1].time if self.points else None

    @property
    def length_m(self) -> float:
        """Track length in meters: sum of great-circle distances between
        consecutive points (in timestamp order)."""
        total = 0.0
        for prev, curr in zip(self.points, self.points[1:], strict=False):
            total += haversine_distance(prev.lat, prev.lon, curr.lat, curr.lon)
        return total


def iter_sequences(rows: Iterable[tuple]) -> Iterator[Sequence]:
    """Build sequences from ``(collection, instance, author, transport, ts,
    lon, lat)`` rows **already sorted** by ``collection, datetime``.

    A sequence is materialized as soon as the collection changes: only one
    sequence lives in memory at a time, even for very large exports.
    Each sequence's points are sorted by timestamp (project requirement:
    a sequence is ordered by image timestamp).
    Rows without timestamp or coordinates are counted in ``skipped`` and
    excluded from the track.
    """
    current: Sequence | None = None
    for collection, instance, author, transport, ts, lon, lat in rows:
        if not collection:
            continue
        if current is None or collection != current.collection:
            if current is not None:
                yield current
            current = Sequence(collection=str(collection), instance=instance)
        if current.instance is None and instance is not None:
            current.instance = str(instance)
        if current.author is None and author is not None:
            current.author = str(author)
        if current.transport is None and transport:
            current.transport = str(transport)
        if ts is None or lon is None or lat is None:
            current.skipped += 1
            continue
        current.points.append(Point(lat=float(lat), lon=float(lon), time=ts))
    if current is not None:
        current.points.sort(key=lambda point: point.time)
        yield current


def jitter_meters(meters: float, rng: random.Random) -> float:
    """Apply a random ±25 % uniform jitter to a distance in meters."""
    return meters * rng.uniform(1 - ANONYMIZE_JITTER, 1 + ANONYMIZE_JITTER)


def trim_track(points: list[Point], first_m: float, last_m: float) -> list[Point]:
    """Remove the first ``first_m`` meters and the last ``last_m`` meters of a
    track (points in timestamp order).

    Points are dropped whole: the start advances to the first point whose
    cumulative distance from the beginning reaches ``first_m``, and the end
    retreats to the last point whose remaining distance to the finish reaches
    ``last_m``. The actually removed distance may therefore exceed the
    requested one by up to one photo interval. Tracks with fewer than two
    points are returned unchanged; if the cuts consume the whole track, an
    empty list is returned.
    """
    n = len(points)
    if n < 2 or (first_m <= 0 and last_m <= 0):
        return list(points)
    segments = [
        haversine_distance(a.lat, a.lon, b.lat, b.lon)
        for a, b in zip(points, points[1:], strict=False)
    ]
    start = 0
    acc = 0.0
    while start < n - 1 and acc < first_m:
        acc += segments[start]
        start += 1
    if acc < first_m:
        start = n  # the cut exceeds the whole track
    end = n - 1
    acc = 0.0
    while end > 0 and acc < last_m:
        acc += segments[end - 1]
        end -= 1
    if acc < last_m:
        end = -1  # the cut exceeds the whole track
    if end < start:
        return []
    return points[start : end + 1]


def anonymize_track(
    points: list[Point], meters: float, rng: random.Random | None = None
) -> list[Point]:
    """Anonymize the start and end of a track: drop the first and last
    ``meters`` meters, each cut jittered independently by ±25 % *of the
    requested distance* (not of the track length) so the exact offsets cannot
    be guessed from the output.
    """
    rng = rng if rng is not None else random.Random()
    return trim_track(points, jitter_meters(meters, rng), jitter_meters(meters, rng))