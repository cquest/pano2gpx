"""Fixture: small synthetic GeoParquet dump resembling the Panoramax STAC schema."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

SCHEMA_SQL = """
CREATE TABLE items (
    id VARCHAR,
    geometry BLOB,
    bbox STRUCT(xmin DOUBLE, ymin DOUBLE, xmax DOUBLE, ymax DOUBLE),
    collection VARCHAR,
    datetime TIMESTAMPTZ,
    license VARCHAR,
    providers STRUCT(id VARCHAR, name VARCHAR, role VARCHAR)[],
    semantics STRUCT(key VARCHAR, value VARCHAR)[],
    instance STRUCT(name VARCHAR, url VARCHAR)
)
"""

# Bounding boxes are the points themselves (xmin = longitude, ymin = latitude).
INSERT_SQL = """
INSERT INTO items VALUES
    -- collA: 3 valid images (inserted out of chronological order) + 1 without date
    ('i1', decode('0001','hex'), {'xmin': 2.35, 'ymin': 48.85, 'xmax': 2.35, 'ymax': 48.85},
     'collA', '2024-01-01 10:05:00+00', 'CC-BY-SA',
     [{'id': 'u1', 'name': 'alice', 'role': 'author'}],
     [{'key': 'transport', 'value': 'bike'}], {'name': 'inst1', 'url': 'https://inst1'}),
    ('i2', decode('0001','hex'), {'xmin': 2.36, 'ymin': 48.86, 'xmax': 2.36, 'ymax': 48.86},
     'collA', '2024-01-01 10:00:00+00', 'CC-BY-SA',
     [{'id': 'u1', 'name': 'alice', 'role': 'author'}],
     [{'key': 'transport', 'value': 'bike'}], {'name': 'inst1', 'url': 'https://inst1'}),
    ('i3', decode('0001','hex'), {'xmin': 2.37, 'ymin': 48.87, 'xmax': 2.37, 'ymax': 48.87},
     'collA', '2024-01-01 10:10:00+00', 'CC-BY-SA',
     [{'id': 'u1', 'name': 'alice', 'role': 'author'}],
     [{'key': 'transport', 'value': 'bike'}], {'name': 'inst1', 'url': 'https://inst1'}),
    ('i4', decode('0001','hex'), {'xmin': 2.38, 'ymin': 48.88, 'xmax': 2.38, 'ymax': 48.88},
     'collA', NULL, 'CC-BY-SA',
     [{'id': 'u1', 'name': 'alice', 'role': 'author'}],
     [{'key': 'transport', 'value': 'bike'}], {'name': 'inst1', 'url': 'https://inst1'}),
    -- collB: 1 valid image + 1 without geometry (NULL bbox)
    ('i5', decode('0001','hex'), {'xmin': 5.0, 'ymin': 43.0, 'xmax': 5.0, 'ymax': 43.0},
     'collB', '2024-02-01 12:00:00+00', 'CC-BY-SA',
     [{'id': 'u2', 'name': 'bob', 'role': 'author'}],
     [{'key': 'transport', 'value': 'car'}], {'name': 'inst2', 'url': 'https://inst2'}),
    ('i6', decode('0001','hex'), NULL,
     'collB', '2024-02-01 12:30:00+00', 'CC-BY-SA',
     [{'id': 'u2', 'name': 'bob', 'role': 'author'}],
     [{'key': 'transport', 'value': 'car'}], {'name': 'inst2', 'url': 'https://inst2'}),
    -- collC: 1 valid image, no transport tag, empty then NULL providers
    ('i7', decode('0001','hex'), {'xmin': 1.0, 'ymin': 4.0, 'xmax': 1.0, 'ymax': 4.0},
     'collC', '2024-03-01 08:00:00+00', 'CC-BY-SA',
     [{'id': 'u1', 'name': 'alice', 'role': 'author'}],
     [], {'name': 'inst1', 'url': 'https://inst1'}),
    ('i8', decode('0001','hex'), {'xmin': 1.1, 'ymin': 4.1, 'xmax': 1.1, 'ymax': 4.1},
     'collC', '2024-03-01 08:05:00+00', 'CC-BY-SA',
     [], [], {'name': 'inst1', 'url': 'https://inst1'}),
    ('i9', decode('0001','hex'), {'xmin': 1.2, 'ymin': 4.2, 'xmax': 1.2, 'ymax': 4.2},
     'collC', '2024-03-01 08:10:00+00', 'CC-BY-SA',
     NULL, NULL, {'name': 'inst1', 'url': 'https://inst1'})
"""


@pytest.fixture
def parquet_path(tmp_path: Path) -> Path:
    """Create a mini Parquet dump and return its path."""
    path = tmp_path / "mini.parquet"
    con = duckdb.connect()
    try:
        con.execute(SCHEMA_SQL)
        con.execute(INSERT_SQL)
        con.execute(f"COPY items TO '{path}' (FORMAT PARQUET)")
    finally:
        con.close()
    return path