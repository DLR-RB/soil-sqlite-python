"""
Database schema creation and versioning for soil-sqlite-python.

Schema version is stored in PRAGMA user_version.
Current version: 1
"""

from __future__ import annotations

import sqlite3


SCHEMA_VERSION = 1
"""Current schema version."""

CREATE_PATH_TABLE = """
CREATE TABLE IF NOT EXISTS path (
    id INTEGER PRIMARY KEY,
    component TEXT NOT NULL,
    parent INTEGER,
    UNIQUE(parent, component)
)
"""

CREATE_PATH_INDEX = """
CREATE INDEX IF NOT EXISTS idx_path_parent_component
ON path(parent, component)
"""

CREATE_SAMPLES_TABLE = """
CREATE TABLE IF NOT EXISTS samples (
    path INTEGER NOT NULL REFERENCES path(id),
    timestamp INTEGER NOT NULL,
    type INTEGER NOT NULL,
    data_value BLOB,
    integer_value INTEGER,
    double_value REAL,
    string_value TEXT,
    PRIMARY KEY(path, timestamp)
) WITHOUT ROWID
"""


def init_schema(conn: sqlite3.Connection) -> None:
    """
    Initialize the database schema.

    Creates tables and indices if they don't exist, and sets the schema version.

    Parameters
    ----------
    conn : sqlite3.Connection
        The database connection.
    """
    conn.execute(CREATE_PATH_TABLE)
    conn.execute(CREATE_PATH_INDEX)
    conn.execute(CREATE_SAMPLES_TABLE)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


def check_schema_version(conn: sqlite3.Connection) -> int:
    """
    Check the schema version of a database.

    Parameters
    ----------
    conn : sqlite3.Connection
        The database connection.

    Returns
    -------
    int
        The schema version.

    Raises
    ------
    ValueError
        If the schema version is incompatible.
    """
    cursor = conn.execute("PRAGMA user_version")
    version = cursor.fetchone()[0]

    if version == 0:
        # No version set - might be a new DB that hasn't been initialized
        # or an incompatible old DB
        # Check if tables exist
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='path'"
        )
        if cursor.fetchone() is None:
            raise ValueError("Database not initialized - no path table found")
        # Tables exist but no version - assume version 1 (initial schema)
        return 1

    if version != SCHEMA_VERSION:
        raise ValueError(
            f"Incompatible schema version: expected {SCHEMA_VERSION}, got {version}"
        )

    return version
