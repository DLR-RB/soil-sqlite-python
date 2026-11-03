"""
soil-sqlite-python — SQLite storage for SOIL.

A SQLite-backed persistence layer for SOIL (stores/loads SOIL trees
and samples), compatible with the Swift soil-sqlite-swift library.

Example
-------
>>> from soil_sqlite import SQLiteStorage
>>> from soil.data import Value, SampleTree, Path, Timestamp
>>>
>>> # Create storage
>>> storage = SQLiteStorage("my_database.sqlite")
>>>
>>> # Store a tree
>>> tree = SampleTree.of_value(Value.integer(42), timestamp=Timestamp.current())
>>> storage.accept(tree, Path("sensor", "temperature"))
>>>
>>> # Retrieve a tree
>>> result = storage.tree(Path("sensor"))
>>> print(result.current_sample)
>>>
>>> # Delete data
>>> storage.delete(Path("sensor", "temperature"))
"""

from __future__ import annotations

from .storage import SQLiteStorage
from .encoding import BlobEncoding, JsonEncoding
from .error import SQLiteOperation, SQLiteErrorHandler, SQLiteErrorContext
from .debug_export import DebugExporter

__all__ = [
    # Main storage class
    "SQLiteStorage",

    # Debug exporter
    "DebugExporter",

    # Encoding
    "BlobEncoding",
    "JsonEncoding",

    # Error handling
    "SQLiteOperation",
    "SQLiteErrorHandler",
    "SQLiteErrorContext",
]

__version__ = "0.1.0"
