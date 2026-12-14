"""
A persistent SOIL storage based on SQLite.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from types import TracebackType
from typing import Self, override

from soil.components import Storage
from soil.data import Path, SampleTree, Timestamp
from soil.encoding.binary import BinaryEncoding
from soil.requests import CompletedRequest, Request

from .database import SQLiteDatabase
from .locking import SQLiteLockingMode
from .stored_type import ValueEncoding

type ErrorHandler = Callable[[Exception], None]


class SQLiteStorage(Storage):
    """
    A persistent storage based on SQLite.

    Each path is mapped to an integer id in the `ids` table, which stores the path component and the id of the parent node.
    The samples are stored in the `values` table, clustered by id and time,
    so that the history of a path is stored contiguously, and the most recent value is found with a single index seek.
    Values use the native SQLite types (`NULL`, `INTEGER`, `REAL`, `TEXT`, `BLOB`) where possible,
    while paths, lists and maps are converted with a value encoding (`BinaryEncoding` by default).
    Timestamps are stored relative to 2001-01-01, which preserves them exactly.
    The database is compatible with `SQLiteStorage` of soil-sqlite-swift.

    The storage can replace `InMemoryStorage`. All operations are performed synchronously,
    so the requests returned by `accept()` and `delete()` are already completed.
    Use `treeSync()` to read without `await`.

    A storage can provide a proxy for a sub-path with `storage(at)`,
    which behaves like a separate storage, but keeps all data below the sub-path of the same database:

    >>> storage = SQLiteStorage("data.sqlite")
    >>> app = storage.storage(at=Path(["app"]))
    >>> app.accept(SampleTree.ofValue(1), Path(["a"]))  # Stored at ["app", "a"]

    Note: Each path can only have one sample per timestamp. A sample with the same timestamp replaces the previous one.
    Each write is a separate transaction. Use `batch()` to combine many writes into a single transaction, which is much faster:

    >>> with storage.batch():
    ...     storage.accept(SampleTree.ofValue("Alice"), Path(["person", "name"]))
    ...     storage.accept(SampleTree.ofValue(30), Path(["person", "age"]))

    Note: The functions of the storage don't raise errors. Errors are reported to the `errorHandler`,
    and a failed write is rolled back entirely. A failed read returns an empty tree.

    Note: The ids are cached in memory, so the database file must not be modified by other connections while it is open.
    Use `SQLiteLockingMode.EXCLUSIVE` to prevent other connections from accessing the file.

    Note: The storage should be closed using `close()` (or a `with` statement) after use.
    """

    _database: SQLiteDatabase

    prefix: Path
    """ The path in the database where the data of this storage is located """

    def __init__(
        self,
        path: str | os.PathLike[str] = ":memory:",
        encoding: ValueEncoding | None = None,
        lockingMode: SQLiteLockingMode = SQLiteLockingMode.NORMAL,
        errorHandler: ErrorHandler | None = None,
    ) -> None:
        """
        Open or create a database.

        Parameters
        ----------
        path:
            The path of the database file, or `:memory:` for a temporary in-memory database.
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
        """
        self._database = SQLiteDatabase(
            os.fspath(path),
            encoding if encoding is not None else BinaryEncoding(),
            lockingMode,
            None,
            errorHandler,
        )
        self.prefix = Path()

    @classmethod
    def _proxy(cls, database: SQLiteDatabase, prefix: Path) -> Self:
        """ Create a storage for a sub-path of a database """
        storage = cls.__new__(cls)
        storage._database = database
        storage.prefix = prefix
        return storage

    def storage(self, at: Path | list[str]) -> Self:
        """
        Get a storage which keeps all data below a sub-path of this storage.

        The returned storage shares the database (including encoding and error handler) with this storage.

        Parameters
        ----------
        at:
            The path relative to this storage

        Returns
        -------
        A storage where all paths are relative to `at`
        """
        return self._proxy(self._database, self.prefix + Path(at))

    def close(self) -> None:
        """
        Close the database, which is shared with all proxies of this storage.

        Releases an exclusive lock on the database file.
        """
        self._database.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exceptionType: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    # MARK: Batches

    def batch(self) -> AbstractContextManager[None]:
        """
        Perform multiple operations in a single transaction.

        Every write of a storage is a separate transaction, which writes at least one page to the database file.
        Combining writes into a batch makes them much faster, e.g. when setting multiple related values:

        >>> with storage.batch():
        ...     storage.accept(SampleTree.ofValue("Alice"), Path(["person", "name"]))
        ...     storage.accept(SampleTree.ofValue(30), Path(["person", "age"]))

        The operations behave as if they were performed separately:
        Reads observe all previous writes of the batch, and a failed write is rolled back alone and reported to the error handler.
        The batch applies to all proxies of the same database, and batches can be nested.

        All operations of the batch must be performed on the calling thread.
        Other threads wait until the batch is completed, so the error handler must not wait for other threads that access the storage.
        If the body raises an error, all changes of the batch are rolled back, and the error is raised again.
        Errors when committing the batch are reported to the error handler, and roll back all changes of the batch.
        """
        return self._database.batch()

    # MARK: Provider

    def treeSync(
        self,
        path: Path = Path(),
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        depth: int | None = None,
        limitPerNode: int | None = None,
    ) -> SampleTree:
        """
        Get the samples of a path and its descendants, without waiting.

        `start` is exclusive and `end` is inclusive. If `start > end`, the interval is reversed,
        so that `end` is the inclusive lower bound and `start` the exclusive upper bound.
        If a limit is given, the oldest samples are returned, unless only an `end` is given or the interval is reversed,
        in which case the most recent samples are returned.

        Parameters
        ----------
        path:
            The path relative to `prefix`
        start:
            The start of the time interval, or `None` for no bound
        end:
            The end of the time interval, or `None` for no bound
        depth:
            The number of levels below `path` to include, or `None` for the full tree
        limitPerNode:
            The maximum number of samples per node, or `None` for no limit

        Returns
        -------
        The samples, or an empty tree if the path doesn't exist or an error occurred
        """
        result = self._database.synchronized(
            lambda database: database.tree(self.prefix + path, start, end, depth, limitPerNode)
        )
        return result if result is not None else SampleTree()

    @override
    async def tree(
        self,
        path: Path = Path(),
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        depth: int | None = None,
        limitPerNode: int | None = None,
    ) -> SampleTree:
        """
        Get the samples of a path and its descendants.

        See `treeSync()` for the rules of the interval. The database is read synchronously.
        """
        return self.treeSync(path, start, end, depth, limitPerNode)

    # MARK: Receiver

    @override
    def accept(self, tree: SampleTree, path: Path = Path()) -> Request:
        """
        Save a tree of samples.

        The tree is written in a single transaction, which is rolled back entirely if an error occurs.
        Samples with the same path and timestamp as an existing sample replace it.

        Parameters
        ----------
        tree:
            The samples to save
        path:
            The path of the tree relative to `prefix`

        Returns
        -------
        A completed request, since the samples are written synchronously
        """
        self._database.synchronized(lambda database: database.accept(tree, self.prefix + path))
        return CompletedRequest()

    # MARK: Storage

    @override
    def delete(
        self,
        path: Path = Path(),
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        depth: int | None = None,
        count: int | None = None,
    ) -> Request:
        """
        Delete the samples of a path and its descendants.

        The time interval, sort order and limit follow the same rules as `treeSync()`,
        so that a `count` deletes exactly the samples of each node which a read with the same parameters returns.
        Descendants of `path` which no longer contain any samples are removed.

        Parameters
        ----------
        path:
            The path relative to `prefix`
        start:
            The start of the time interval (exclusive), or `None` for no bound
        end:
            The end of the time interval (inclusive), or `None` for no bound
        depth:
            The number of levels below `path` to include, or `None` for the full tree
        count:
            The maximum number of samples to delete per node, in the sort order of reads,
            or `None` to delete all samples in the interval

        Returns
        -------
        A completed request, since the samples are deleted synchronously
        """
        self._database.synchronized(
            lambda database: database.delete(self.prefix + path, start, end, depth, count)
        )
        return CompletedRequest()
