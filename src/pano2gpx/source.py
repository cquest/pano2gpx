"""DuckDB access to the Panoramax GeoParquet dump (local or remote via HTTP).

No Panoramax HTTP API is called: only SQL queries are executed against the
Parquet file (direct download or HTTP range queries through the DuckDB
``httpfs`` extension).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime

import duckdb

#: Official URL of the Panoramax GeoParquet dump (weekly export).
DUMP_URL = "https://api.panoramax.xyz/data/geoparquet/panoramax.parquet"

#: Columns expected from the STAC GeoParquet schema (checked by ``inspect``).
REQUIRED_COLUMNS = frozenset(
    {"id", "geometry", "bbox", "collection", "datetime", "providers", "semantics", "instance"}
)

_REMOTE_RE = re.compile(r"^https?://", re.IGNORECASE)


def is_remote(source: str) -> bool:
    """True if ``source`` is an HTTP(S) URL (remote access via HTTP ranges)."""
    return bool(_REMOTE_RE.match(source))


def _quote_path(source: str) -> str:
    """Escape a path/URL for SQL injection (double single quotes)."""
    return source.replace("'", "''")


def read_parquet_expr(source: str) -> str:
    """SQL ``read_parquet('...')`` expression for the given source."""
    return f"read_parquet('{_quote_path(source)}')"


@dataclass
class Filters:
    """Export filters, all optional, combined with AND.

    Multi-value filters (collections, instances, authors, transports) are
    combined with OR among themselves.
    """

    #: (west, south, east, north) — bounding box in decimal degrees.
    bbox: tuple[float, float, float, float] | None = None
    #: Collection (sequence) identifiers to include.
    collections: list[str] = field(default_factory=list)
    #: Panoramax instance names to include.
    instances: list[str] = field(default_factory=list)
    #: Minimum capture date/time (inclusive).
    since: datetime | None = None
    #: Maximum capture date/time (inclusive).
    until: datetime | None = None
    #: Panoramax account names (authors) to include.
    authors: list[str] = field(default_factory=list)
    #: ``transport`` semantic tag values (car, bike, …) to include.
    transports: list[str] = field(default_factory=list)

    def validate(self) -> None:
        """Check bounding box bounds consistency."""
        if self.bbox is not None:
            west, south, east, north = self.bbox
            if not (-180.0 <= west <= 180.0 and -180.0 <= east <= 180.0):
                raise ValueError("bbox: longitudes must be between -180 and 180")
            if not (-90.0 <= south <= 90.0 and -90.0 <= north <= 90.0):
                raise ValueError("bbox: latitudes must be between -90 and 90")
            if west > east:
                raise ValueError("bbox: west must be <= east")
            if south > north:
                raise ValueError("bbox: south must be <= north")


def connect(source: str) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection ready to query ``source``.

    Installs/loads the ``httpfs`` extension only for a remote source.
    """
    con = duckdb.connect()
    if is_remote(source):
        con.install_extension("httpfs")
        con.load_extension("httpfs")
    return con


def describe_schema(con: duckdb.DuckDBPyConnection, source: str) -> dict[str, str]:
    """Return ``{column_name: type}`` for the Parquet file ``source``."""
    rel = read_parquet_expr(source)
    rows = con.execute(f"DESCRIBE SELECT * FROM {rel} LIMIT 0").fetchall()
    return {str(r[0]): str(r[1]) for r in rows}


def sample_rows(
    con: duckdb.DuckDBPyConnection, source: str, limit: int = 5
) -> list[tuple]:
    """A few sample rows (collection, instance, author, date, lat, lon)."""
    rel = read_parquet_expr(source)
    sql = f"""
        SELECT collection,
               instance.name AS instance,
               {AUTHOR_EXPR} AS author,
               datetime AS ts,
               bbox.ymin AS lat,
               bbox.xmin AS lon
        FROM {rel}
        LIMIT ?
    """
    return con.execute(sql, [limit]).fetchall()


#: SQL expression for the author account name (first provider = Panoramax account).
#: ``len(providers) >= 1`` avoids any out-of-bounds access on empty/NULL lists.
AUTHOR_EXPR = "CASE WHEN len(providers) >= 1 THEN providers[1].name END"

#: SQL expression for the ``transport`` tag values of an image (distinct, joined).
TRANSPORT_EXPR = (
    "array_to_string(list_distinct(list_transform("
    "list_filter(semantics, lambda s: s.key = 'transport'), "
    "lambda s: s.value)), ',')"
)


def build_where(filters: Filters) -> tuple[str, list]:
    """Build the ``WHERE`` clause and the matching parameters."""
    filters.validate()
    clauses: list[str] = []
    params: list = []

    if filters.bbox is not None:
        west, south, east, north = filters.bbox
        clauses.append(
            "bbox.xmin >= ? AND bbox.xmax <= ? AND bbox.ymin >= ? AND bbox.ymax <= ?"
        )
        params += [west, south, east, north]

    if filters.collections:
        placeholders = ", ".join("?" for _ in filters.collections)
        clauses.append(f"collection IN ({placeholders})")
        params += filters.collections

    if filters.instances:
        placeholders = ", ".join("?" for _ in filters.instances)
        clauses.append(f"instance.name IN ({placeholders})")
        params += filters.instances

    if filters.since is not None:
        clauses.append("datetime >= ?")
        params.append(filters.since)

    if filters.until is not None:
        clauses.append("datetime <= ?")
        params.append(filters.until)

    if filters.authors:
        placeholders = ", ".join("?" for _ in filters.authors)
        clauses.append(f"({AUTHOR_EXPR}) IN ({placeholders})")
        params += filters.authors

    if filters.transports:
        # Multiple values combined with OR (a single image matches if any of
        # the requested modes is tagged on it).
        transport_clauses = [
            "(len(list_filter(semantics, "
            "lambda s: s.key = 'transport' AND s.value = ?)) > 0)"
            for _ in filters.transports
        ]
        clauses.append("(" + " OR ".join(transport_clauses) + ")")
        params += filters.transports

    where = " AND ".join(clauses) if clauses else "TRUE"
    return where, params


def sequence_query(source: str, filters: Filters) -> tuple[str, list]:
    """SQL query for filtered images, ordered by sequence then timestamp.

    Returns ``(sql, params)``. The produced rows have columns:
    ``collection, instance, author, transport, ts, lon, lat``.
    """
    where, params = build_where(filters)
    rel = read_parquet_expr(source)
    sql = f"""
        SELECT collection,
               instance.name AS instance,
               {AUTHOR_EXPR} AS author,
               {TRANSPORT_EXPR} AS transport,
               datetime AS ts,
               bbox.xmin AS lon,
               bbox.ymin AS lat
        FROM {rel}
        WHERE {where}
        ORDER BY collection, datetime
    """
    return sql, params


def iter_rows(
    con: duckdb.DuckDBPyConnection, sql: str, params: list, batch: int = 10_000
) -> Iterator[tuple]:
    """Iterate over result rows in batches (controlled memory usage)."""
    result = con.execute(sql, params)
    try:
        while True:
            rows = result.fetchmany(batch)
            if not rows:
                break
            yield from rows
    finally:
        result.close()


def tag_stats(
    con: duckdb.DuckDBPyConnection,
    source: str,
    filters: Filters,
    limit: int = 50,
) -> list[tuple[str, str, int]]:
    """List the most frequent semantic tags ``(key, value, count)``.

    Expensive query (scans the ``semantics`` column); filter if possible.
    """
    where, params = build_where(filters)
    rel = read_parquet_expr(source)
    sql = f"""
        SELECT sem.key AS tag, sem.value AS val, COUNT(*) AS n
        FROM {rel}, UNNEST(semantics) AS t(sem)
        WHERE {where}
        GROUP BY 1, 2
        ORDER BY n DESC
        LIMIT ?
    """
    return con.execute(sql, params + [limit]).fetchall()