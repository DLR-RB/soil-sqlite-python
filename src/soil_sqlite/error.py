"""
Errors of the SQLite storage.

The functions of the storage follow the SOIL storage interface and don't raise errors for failed operations.
Instead, errors are passed to the optional `errorHandler` of the storage.
Opening a database raises the errors directly.
"""

from __future__ import annotations


class SQLiteStorageError(Exception):
    """The base class of all errors of the SQLite storage"""


class SQLiteError(SQLiteStorageError):
    """An SQLite function returned an error code"""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"SQLite error {code}: {message}")
        self.code = code
        """ The SQLite result code (e.g. `5` for `SQLITE_BUSY`), or `-1` if unknown """
        self.message = message
        """ The message of SQLite """


class InvalidValueError(SQLiteStorageError):
    """A stored value could not be decoded"""

    def __init__(self, message: str) -> None:
        super().__init__(f"Invalid stored value: {message}")
        self.message = message


class UnsupportedSchemaVersionError(SQLiteStorageError):
    """The database was created by a newer version of the library"""

    def __init__(self, version: int) -> None:
        super().__init__(f"Unsupported database schema version {version}")
        self.version = version
