"""Grouping of dump images into sequences (collections) ordered by timestamp."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime

from gpxpy.geo import haversine_distance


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