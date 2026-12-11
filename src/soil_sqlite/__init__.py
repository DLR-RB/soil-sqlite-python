"""
soil-sqlite-python — SQLite storage for SOIL.

A persistent SOIL storage based on SQLite, with optional persistence of large data in separate files.
The database format is identical to soil-sqlite-swift, so databases can be shared between both libraries
(when using the same encoding for paths, lists and maps).

Example
-------
>>> from soil.data import Path, SampleTree
>>> from soil_sqlite import SQLiteStorage
>>>
>>> storage = SQLiteStorage("my_database.sqlite")
>>> storage.accept(SampleTree.ofValue(42), Path(["sensor", "value"]))
>>> tree = storage.treeSync(Path(["sensor"]))
"""

from __future__ import annotations

from .error import (
    InvalidValueError,
    SQLiteError,
    SQLiteStorageError,
    UnsupportedSchemaVersionError,
)
from .file_storage import SQLiteFileStorage
from .file_types import FileValueTypes
from .locking import SQLiteLockingMode
from .debug_export import DebugExporter
from .storage import SQLiteStorage
from .stored_type import StoredType, ValueEncoding

__all__ = [
    "DebugExporter",
    "FileValueTypes",
    "InvalidValueError",
    "SQLiteError",
    "SQLiteFileStorage",
    "SQLiteLockingMode",
    "SQLiteStorage",
    "SQLiteStorageError",
    "StoredType",
    "UnsupportedSchemaVersionError",
    "ValueEncoding",
]

__version__ = "1.0.0"
