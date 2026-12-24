"""Tests of the data access module (SQL, filters, schema)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from pano2gpx.source import (
    AUTHOR_EXPR,
    REQUIRED_COLUMNS,
    Filters,
    build_where,
    connect,
    describe_schema,
    is_remote,
    iter_rows,
    sample_rows,
    sequence_query,
    tag_stats,
)


def test_is_remote() -> None:
    assert is_remote("https://api.panoramax.xyz/data/geoparquet/panoramax.parquet")
    assert is_remote("http://example.fr/x.parquet")
    assert not is_remote("/tmp/x.parquet")
    assert not is_remote("my_file.parquet")


def test_build_where_empty() -> None:
    where, params = build_where(Filters())
    assert where == "TRUE"
    assert params == []


def test_build_where_all_filters() -> None:
    filters = Filters(
        bbox=(2.0, 48.0, 3.0, 49.0),
        collections=["collA", "collB"],
        instances=["inst1"],
        since=datetime(2024, 1, 1, tzinfo=UTC),
        until=datetime(2024, 2, 1, tzinfo=UTC),
        authors=["alice", "bob"],
        transports=["bike", "car"],
    )
    where, params = build_where(filters)
    assert "bbox.xmin >= ?" in where
    assert "collection IN (?, ?)" in where
    assert "instance.name IN (?)" in where
    assert "datetime >= ?" in where
    assert "datetime <= ?" in where
    assert f"({AUTHOR_EXPR}) IN (?, ?)" in where
    assert where.count("s.key = 'transport'") == 2
    # 4 (bbox) + 2 (collections) + 1 (instance) + 2 (dates) + 2 (authors) + 2 (transports)
    assert len(params) == 13


@pytest.mark.parametrize(
    "bbox",
    [(3.0, 48.0, 2.0, 49.0), (2.0, 49.0, 3.0, 48.0), (200.0, 0.0, 3.0, 1.0)],
)
def test_invalid_bbox_filters(bbox: tuple[float, float, float, float]) -> None:
    with pytest.raises(ValueError):
        Filters(bbox=bbox).validate()


def test_schema_and_sample(parquet_path: Path) -> None:
    con = connect(str(parquet_path))
    schema = describe_schema(con, str(parquet_path))
    assert set(schema) >= REQUIRED_COLUMNS
    rows = sample_rows(con, str(parquet_path), limit=3)
    assert len(rows) == 3
    assert all(len(row) == 6 for row in rows)


def test_sequence_query_ordered(parquet_path: Path) -> None:
    sql, _params = sequence_query(str(parquet_path), Filters())
    assert "ORDER BY collection, datetime" in sql
    assert "read_parquet(" in sql


def test_query_author_filter(parquet_path: Path) -> None:
    con = connect(str(parquet_path))
    sql, params = sequence_query(str(parquet_path), Filters(authors=["bob"]))
    collections = {row[0] for row in iter_rows(con, sql, params)}
    assert collections == {"collB"}


def test_query_transport_filter(parquet_path: Path) -> None:
    con = connect(str(parquet_path))
    sql, params = sequence_query(str(parquet_path), Filters(transports=["bike"]))
    collections = {row[0] for row in iter_rows(con, sql, params)}
    assert collections == {"collA"}


def test_query_multiple_transports_or(parquet_path: Path) -> None:
    con = connect(str(parquet_path))
    sql, params = sequence_query(str(parquet_path), Filters(transports=["bike", "car"]))
    collections = {row[0] for row in iter_rows(con, sql, params)}
    # bike → collA; car → collB; combined with OR
    assert collections == {"collA", "collB"}


def test_query_bbox_and_date_filter(parquet_path: Path) -> None:
    con = connect(str(parquet_path))
    filters = Filters(
        bbox=(2.0, 48.0, 3.0, 49.0),
        since=datetime(2024, 1, 1, tzinfo=UTC),
        until=datetime(2024, 1, 31, tzinfo=UTC),
    )
    sql, params = sequence_query(str(parquet_path), filters)
    rows = list(iter_rows(con, sql, params))
    assert {row[0] for row in rows} == {"collA"}


def test_iter_rows_batched(parquet_path: Path) -> None:
    con = connect(str(parquet_path))
    sql, params = sequence_query(str(parquet_path), Filters())
    rows = list(iter_rows(con, sql, params, batch=2))
    assert len(rows) == 9


def test_tag_stats(parquet_path: Path) -> None:
    con = connect(str(parquet_path))
    stats = tag_stats(con, str(parquet_path), Filters())
    assert ("transport", "bike", 4) in stats
    assert ("transport", "car", 2) in stats