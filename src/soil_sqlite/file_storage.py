from __future__ import annotations

import os
from typing import Self, override

from soil.data import Path
from soil.encoding.binary import BinaryEncoding

from .database import SQLiteDatabase
from .external_files import ExternalFiles
from .file_types import FileValueTypes
from .locking import SQLiteLockingMode
from .storage import ErrorHandler, SQLiteStorage
from .stored_type import ValueEncoding


class SQLiteFileStorage(SQLiteStorage):
    """
    A persistent storage based on SQLite, which stores large values in separate files.

    The storage behaves like `SQLiteStorage`, but values of the `fileTypes` (only data by default)
    with at least `minimumFileSize` bytes are written to files in a directory, and the database only stores the name of the file.
    This keeps the database small and fast for large values (e.g. images or recordings),
    which SQLite handles less efficiently than the file system.
    All other values are stored in the database.

    >>> storage = SQLiteFileStorage("data.sqlite", directory="files")
    >>> storage.accept(SampleTree.ofValue(image), Path(["camera", "image"]))  # Stored in a file
    >>> storage.accept(SampleTree.ofValue(1), Path(["camera", "count"]))      # Stored in the database

    Strings are stored as UTF-8, and paths, lists and maps with the `encoding` of the storage.
    The size of a path, list or map is the size of its encoded content.
    The `fileTypes` and the `minimumFileSize` only apply to new values,
    so they can be changed when the storage is opened again, and existing values in files remain readable.

    Note: Reading a value from a file takes longer than reading it from the database, since the file has to be opened.
    A low `minimumFileSize` can make reads of many values (e.g. the history of a path) much slower.

    Files are only created and deleted as part of the transactions of the database:
    Each value gets a new file, which is deleted again if the write is rolled back,
    and the files of replaced or deleted values are deleted when the transaction is committed.
    If the process ends during a transaction, or a file can't be deleted, unreferenced files remain in the directory,
    which can be removed with `removeUnreferencedFiles()`.

    Note: The directory belongs to the storage. Other files in the directory are deleted by `removeUnreferencedFiles()`.

    Note: The database and the directory must be used together. Opening the database with `SQLiteStorage`
    reports an error for each value stored in a file.
    """

    defaultMinimumFileSize = 100_000
    """ The default minimum size of values stored in files. Above about 100 kB, reading blobs from files is faster than reading them from SQLite. """

    defaultFileTypes = FileValueTypes.DATA
    """ The default types stored in files """

    directory: os.PathLike[str] | str
    """ The directory containing the files of large values """

    fileTypes: FileValueTypes
    """ The value types that are stored in files, if they have at least `minimumFileSize` bytes """

    minimumFileSize: int
    """ The minimum size in bytes of values that are stored in files """

    def __init__(
        self,
        path: str | os.PathLike[str] = ":memory:",
        directory: str | os.PathLike[str] = "files",
        fileTypes: FileValueTypes = defaultFileTypes,
        minimumFileSize: int = defaultMinimumFileSize,
        encoding: ValueEncoding | None = None,
        lockingMode: SQLiteLockingMode = SQLiteLockingMode.NORMAL,
        errorHandler: ErrorHandler | None = None,
    ) -> None:
        """
        Open or create a database, and a directory for large values.

        Parameters
        ----------
        path:
            The path of the database file, or `:memory:` for a temporary in-memory database.
        directory:
            The directory for the files of large values, which is created if needed.
        fileTypes:
            The value types that are stored in files, if they are large enough.
            Changing the types only affects new values.
        minimumFileSize:
            The minimum size in bytes of values that are stored in files.
            Changing the size only affects new values.
        encoding:
            The encoding of paths, lists and maps (defaults to `BinaryEncoding`).
            The same encoding must be used every time the database is opened.
        lockingMode:
            The access of other connections to the database file while it's open.
            Has no effect for in-memory databases.
        errorHandler:
            A function called when an operation fails.

        Raises
        ------
        SQLiteStorageError
            If the database can't be opened, is locked by another connection, or has an incompatible schema.
        OSError
            If the directory can't be created.
        """
        files = ExternalFiles(directory, fileTypes, minimumFileSize)
        self._database = SQLiteDatabase(
            os.fspath(path),
            encoding if encoding is not None else BinaryEncoding(),
            lockingMode,
            files,
            errorHandler,
        )
        self.prefix = Path()
        self._setFiles(files)

    def _setFiles(self, files: ExternalFiles) -> None:
        self._files = files
        self.directory = files.directory
        self.fileTypes = files.types
        self.minimumFileSize = files.minimumSize

    @override
    def storage(self, at: Path | list[str]) -> Self:
        """
        Get a storage which keeps all data below a sub-path of this storage.

        The returned storage shares the database and the files (including encoding, file types and error handler) with this storage.
        """
        proxy = self._proxy(self._database, self.prefix + Path(at))
        proxy._setFiles(self._files)
        return proxy

    def removeUnreferencedFiles(self) -> int:
        """
        Delete all files in the directory which are not referenced by the database.

        Unreferenced files remain if the process ends while a write or delete is in progress, or if a file can't be deleted.
        Since all files in the directory are checked, this can take a while for large databases,
        so it should be called occasionally, e.g. after opening the storage.
        Files of a batch in progress are kept.

        Returns
        -------
        The number of deleted files
        """
        result = self._database.synchronized(lambda database: database.removeUnreferencedFiles())
        return result if result is not None else 0
