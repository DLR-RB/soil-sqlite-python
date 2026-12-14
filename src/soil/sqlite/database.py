"""
The shared database behind one or more storages.

The data is stored in two tables:

```sql
CREATE TABLE ids (
    id INTEGER PRIMARY KEY,  -- The id of the node (the root node has the implicit id 0)
    parent INTEGER NOT NULL, -- The id of the parent node
    name TEXT NOT NULL,      -- The path component of the node
    UNIQUE (parent, name)
);

CREATE TABLE "values" (
    id INTEGER NOT NULL,     -- The id of the node
    time REAL NOT NULL,      -- Seconds since 2001-01-01 00:00:00 UTC
    type INTEGER NOT NULL,   -- The SOIL value type
    value,                   -- The value, using the native SQLite type where possible
    PRIMARY KEY (id, time)
) WITHOUT ROWID;
```

The `ids` table forms a tree, where each node stores only its own path component, so components can contain any characters.
The full table is loaded into memory when the database is opened,
so that resolving paths and traversing sub-trees requires no queries.
New nodes are assigned the next unused id, which is tracked in memory.

If a directory for files is configured, large values of the selected types are written to files,
and the rows store the type code plus `FILE_OFFSET` and the name of the file as `TEXT`.
See `ExternalFiles` for the handling of files in transactions.

The database is not thread-safe by itself. All access must happen within `synchronized()` or `batch()`.
"""

from __future__ import annotations

import contextlib
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import islice
from typing import Any

from soil.data import Path, Sample, SampleTree, Timestamp, Value

from .error import (
    InvalidValueError,
    SQLiteError,
    SQLiteStorageError,
    UnsupportedSchemaVersionError,
)
from .external_files import ExternalFiles
from .locking import SQLiteLockingMode
from .stored_type import (
    FILE_OFFSET,
    StoredType,
    ValueEncoding,
    bindableValue,
    decodeContent,
    storedValue,
)

SCHEMA_VERSION = 1
""" The current version of the database schema, stored in `PRAGMA user_version` """

type ErrorHandler = Callable[[Exception], None]

_REFERENCE_DATE = datetime(2001, 1, 1, tzinfo=UTC)
""" The reference date of the stored timestamps """

_ONE_MICROSECOND = timedelta(microseconds=1)


def referenceInterval(timestamp: Timestamp) -> float:
    """ The seconds since the reference date (2001-01-01), which preserves timestamps exactly """
    return ((timestamp - _REFERENCE_DATE) // _ONE_MICROSECOND) / 1_000_000  # pyright: ignore[reportOperatorIssue]


def timestampFromReferenceInterval(seconds: float) -> Timestamp:
    """ Create a timestamp from the seconds since the reference date (2001-01-01) """
    return Timestamp(2001, 1, 1, tzinfo=UTC) + timedelta(seconds=seconds)


# MARK: - Statements

_SELECT = 'SELECT time, type, value FROM "values" WHERE id = ?'
# The limit is applied while fetching rows instead of using `LIMIT`, since the rows are read in index order.
_SELECT_ASCENDING = f"{_SELECT} AND time > ? AND time <= ? ORDER BY time ASC"
_SELECT_DESCENDING = f"{_SELECT} AND time > ? AND time <= ? ORDER BY time DESC"
_SELECT_REVERSED = f"{_SELECT} AND time >= ? AND time < ? ORDER BY time DESC"

_DELETE = 'DELETE FROM "values" WHERE id = ?'
_DELETE_VALUE = f"{_DELETE} AND time = ?"
_DELETE_VALUES = f"{_DELETE} AND time > ? AND time <= ?"
_DELETE_VALUES_REVERSED = f"{_DELETE} AND time >= ? AND time < ?"

_SELECT_FILE_VALUES = f'SELECT value FROM "values" WHERE id = ? AND type >= {FILE_OFFSET}'
_SELECT_FILE = f"{_SELECT_FILE_VALUES} AND time = ?"
_SELECT_FILES = f"{_SELECT_FILE_VALUES} AND time > ? AND time <= ?"
_SELECT_FILES_REVERSED = f"{_SELECT_FILE_VALUES} AND time >= ? AND time < ?"
_SELECT_ALL_FILES = f'SELECT value FROM "values" WHERE type >= {FILE_OFFSET}'

_INSERT_VALUE = 'INSERT OR REPLACE INTO "values" (id, time, type, value) VALUES (?, ?, ?, ?)'
_HAS_VALUES = 'SELECT EXISTS (SELECT 1 FROM "values" WHERE id = ?)'


# MARK: - Intervals

@dataclass(frozen=True)
class TimeBounds:
    """
    The bounds of a time interval, following the SOIL rules.

    `start` is exclusive and `end` is inclusive, unless `start > end`,
    in which case `end` is the inclusive lower bound and `start` the exclusive upper bound.
    Missing bounds are replaced by infinity, so that the same statements can be used for all intervals.
    """

    lower: float
    """ The lower bound in seconds since the reference date (exclusive, unless reversed) """
    upper: float
    """ The upper bound in seconds since the reference date (inclusive, unless reversed) """
    isReversed: bool
    """ Indicates that `start > end`, so that `lower` is inclusive and `upper` is exclusive """

    @staticmethod
    def of(start: Timestamp | None, end: Timestamp | None) -> TimeBounds:
        lower = referenceInterval(start) if start is not None else None
        upper = referenceInterval(end) if end is not None else None
        if lower is not None and upper is not None and lower > upper:
            return TimeBounds(upper, lower, True)
        return TimeBounds(
            -float("inf") if lower is None else lower,
            float("inf") if upper is None else upper,
            False,
        )


class SampleQuery:
    """
    The selection of samples for each node of a tree request.

    The ordering determines which samples are returned when a limit is applied:
    - No start given, or a reversed interval: the most recent samples, in descending order
    - Otherwise: the oldest samples, in ascending order
    """

    def __init__(
        self,
        connection: sqlite3.Connection,
        start: Timestamp | None,
        end: Timestamp | None,
        limit: int | None,
        encoding: ValueEncoding,
        files: ExternalFiles | None,
    ) -> None:
        self._connection = connection
        self._bounds = TimeBounds.of(start, end)
        self._limit = max(0, limit) if limit is not None else None
        self._encoding = encoding
        self._files = files
        if self._bounds.isReversed:
            self._statement = _SELECT_REVERSED
        elif start is None:
            # No start given: descending
            self._statement = _SELECT_DESCENDING
        else:
            self._statement = _SELECT_ASCENDING

    def _rows(self, id: int) -> list[tuple[Any, ...]]:
        if self._limit == 0:
            return []
        cursor = self._connection.execute(self._statement, (id, self._bounds.lower, self._bounds.upper))
        try:
            return list(islice(cursor, self._limit))
        finally:
            # The remaining rows are discarded
            cursor.close()

    def samples(self, id: int) -> list[Sample]:
        """ Read the matching samples of a single node, in the order of the query """
        samples: list[Sample] = []
        for time, code, raw in self._rows(id):
            if self._files is not None:
                value = _valueWithFiles(code, raw, self._encoding, self._files)
            else:
                value = storedValue(code, raw, self._encoding)
            samples.append(Sample(value, timestampFromReferenceInterval(time)))
        return samples

    def times(self, id: int) -> list[float]:
        """ Read the times of the matching samples of a single node (in seconds since the reference date), without decoding the values """
        return [row[0] for row in self._rows(id)]


def _valueWithFiles(code: int, raw: Any, encoding: ValueEncoding, files: ExternalFiles) -> Value:
    """
    Read a value stored in the database or in a file from a row.

    Files are read independent of the selected types, which only apply to new values.
    """
    if code < FILE_OFFSET:
        return storedValue(code, raw, encoding)
    try:
        storedType = StoredType(code - FILE_OFFSET)
    except ValueError:
        raise InvalidValueError(f"Unknown type {code}") from None
    content = files.read(raw)
    match storedType:
        case StoredType.DATA:
            return Value(content)
        case StoredType.STRING:
            return Value(content.decode("utf-8", errors="replace"))
        case StoredType.PATH | StoredType.LIST | StoredType.MAP:
            return decodeContent(content, storedType, encoding)
        case _:
            raise InvalidValueError(f"Type {storedType.valueType} can't be stored in a file")


# MARK: - Database

class _IdNode:
    """ A cached node of the `ids` table """

    __slots__ = ("children", "id")

    def __init__(self, id: int) -> None:
        self.id = id
        self.children: dict[str, _IdNode] = {}


class SQLiteDatabase:
    """ The shared database behind one or more storages """

    def __init__(
        self,
        path: str,
        encoding: ValueEncoding,
        lockingMode: SQLiteLockingMode,
        files: ExternalFiles | None = None,
        errorHandler: ErrorHandler | None = None,
    ) -> None:
        """
        Open or create a database, and load the cached ids.

        Raises
        ------
        SQLiteStorageError
            If the database can't be opened, is locked, or has an incompatible schema
        """
        self._lock = threading.RLock()
        """ The lock to synchronize access to the connection and the cached ids. It's reentrant, so that operations of a batch can acquire it again. """
        self._isInBatch = False
        """ Indicates that a `batch()` is in progress, so that operations use savepoints instead of transactions """
        self._encoding = encoding
        self._files = files
        self._errorHandler = errorHandler
        self._isClosed = False
        try:
            # Transactions are managed explicitly
            self._connection = sqlite3.connect(path, timeout=0, isolation_level=None, check_same_thread=False)
        except sqlite3.Error as error:
            raise _convert(error) from error
        try:
            self._configure(lockingMode)
            self._root, self._largestId = self._loadIds()
        except BaseException:
            self._connection.close()
            raise

    def _configure(self, lockingMode: SQLiteLockingMode) -> None:
        """ Configure the connection, and create the schema if the database is new """
        connection = self._connection
        try:
            if lockingMode == SQLiteLockingMode.EXCLUSIVE:
                # Must be set before WAL is used, so that no shared memory for the WAL index is needed.
                # The lock is acquired by the first read below, and kept until the connection is closed.
                connection.execute("PRAGMA locking_mode = EXCLUSIVE").close()
            # WAL is much faster for frequent small transactions, and `NORMAL` is safe with WAL
            connection.execute("PRAGMA journal_mode = WAL").close()
            connection.execute("PRAGMA synchronous = NORMAL").close()
            connection.execute("PRAGMA temp_store = MEMORY").close()
            # A new database has version 0
            cursor = connection.execute("PRAGMA user_version")
            version = cursor.fetchone()[0]
            cursor.close()
            if version == SCHEMA_VERSION:
                return
            if version != 0:
                raise UnsupportedSchemaVersionError(version)
            connection.execute("BEGIN")
            try:
                connection.execute(
                    "CREATE TABLE ids ("
                    "id INTEGER PRIMARY KEY, parent INTEGER NOT NULL, name TEXT NOT NULL, UNIQUE (parent, name))"
                )
                connection.execute(
                    'CREATE TABLE "values" ('
                    "id INTEGER NOT NULL, time REAL NOT NULL, type INTEGER NOT NULL, value, "
                    "PRIMARY KEY (id, time)) WITHOUT ROWID"
                )
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                connection.execute("COMMIT")
            except BaseException:
                self._ignoringErrors("ROLLBACK")
                raise
        except sqlite3.Error as error:
            raise _convert(error) from error

    def _loadIds(self) -> tuple[_IdNode, int]:
        """ Load the full id table into a tree """
        root = _IdNode(0)
        nodes: dict[int, _IdNode] = {0: root}
        links: list[tuple[int, int, str]] = []
        largestId = 0
        for id, parent, name in self._connection.execute("SELECT id, parent, name FROM ids"):
            nodes[id] = _IdNode(id)
            links.append((id, parent, name))
            largestId = max(largestId, id)
        # Link after loading all nodes, so that the order of the rows doesn't matter
        for id, parent, name in links:
            if parent not in nodes:
                raise InvalidValueError(f"Node {id} refers to missing parent {parent}")
            nodes[parent].children[name] = nodes[id]
        return root, largestId

    def close(self) -> None:
        """ Close the connection, which releases an exclusive lock """
        with self._lock:
            if not self._isClosed:
                self._isClosed = True
                self._connection.close()

    # MARK: Synchronization

    def synchronized[T](self, operation: Callable[[SQLiteDatabase], T]) -> T | None:
        """
        Perform an operation while holding the lock.

        Errors are reported after releasing the lock, so that the error handler can access the storage.
        Within a `batch()`, the lock is still held by the batch, so the handler can only access the storage from the same thread.

        Returns
        -------
        The result of the operation, or `None`, if an error occurred
        """
        try:
            with self._lock:
                return operation(self)
        except Exception as error:
            self._report(error if isinstance(error, SQLiteStorageError) else _convertAny(error))
            return None

    def _report(self, error: Exception) -> None:
        if self._errorHandler is not None:
            self._errorHandler(error)

    def _ignoringErrors(self, statement: str) -> None:
        try:
            self._connection.execute(statement).close()
        except sqlite3.Error:
            pass

    def _fetchOne(self, statement: str, parameters: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
        """ Get the first row of a statement, and finish the statement """
        cursor = self._execute(statement, parameters)
        try:
            return cursor.fetchone()
        finally:
            cursor.close()

    def _execute(self, statement: str, parameters: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        try:
            return self._connection.execute(statement, parameters)
        except sqlite3.Error as error:
            raise _convert(error) from error

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """
        Run an operation in a transaction, which is rolled back if an error occurs.

        After a rollback, the cached ids are reloaded from the database,
        since the operation may have added nodes that no longer exist.
        """
        if self._isInBatch:
            # Within a batch, a savepoint allows rolling back only the failed operation
            with self._savepoint():
                yield
            return
        self._execute("BEGIN").close()
        try:
            yield
            self._execute("COMMIT").close()
        except BaseException:
            self._rollback()
            raise
        if self._files is not None:
            self._files.commit()

    @contextmanager
    def _savepoint(self) -> Iterator[None]:
        """
        Run an operation in a savepoint within the transaction of a batch.

        If an error occurs, only the changes of the operation are rolled back, and the batch continues.
        """
        self._execute("SAVEPOINT operation").close()
        mark = self._files.mark if self._files is not None else None
        try:
            yield
            self._execute("RELEASE operation").close()
        except BaseException:
            # Rolling back to a savepoint keeps it on the stack, so it must be released afterwards
            self._ignoringErrors("ROLLBACK TO operation")
            self._ignoringErrors("RELEASE operation")
            if mark is not None and self._files is not None:
                self._files.rollbackTo(mark)
            self._reloadIds()
            raise

    def _rollback(self) -> None:
        """ Roll back the current transaction, delete the files it created, and reload the cached ids, which may contain rolled back changes """
        self._ignoringErrors("ROLLBACK")
        if self._files is not None:
            self._files.rollback()
        self._reloadIds()

    def _reloadIds(self) -> None:
        """ Replace the cached ids with the content of the `ids` table """
        with contextlib.suppress(Exception):
            self._root, self._largestId = self._loadIds()

    @contextmanager
    def batch(self) -> Iterator[None]:
        """
        Perform multiple operations in a single transaction.

        Each transaction writes at least one page to the database file when it's committed,
        which is most of the cost of a small write. A batch commits all of its writes at once.

        Operations within the batch still behave as if they were performed separately:
        A failed operation is rolled back alone (using a savepoint) and reported to the error handler,
        and reads observe all previous writes of the batch.
        Batches can be nested, in which case the inner batch is part of the outer one.

        The lock is held for the whole batch, so other threads have to wait until it completes.
        If the body raises an error, all changes of the batch are rolled back and the error is raised again.
        Errors when starting or committing the transaction are reported to the error handler.
        If the transaction can't be started, the operations are performed without a batch.
        If it can't be committed, all changes of the batch are rolled back.
        """
        failure: Exception | None = None
        # The error is reported after releasing the lock
        with self._lock:
            if self._isInBatch:
                yield
                return
            started = True
            try:
                self._execute("BEGIN").close()
            except Exception as error:
                failure = error
                started = False
            if not started:
                yield
            else:
                self._isInBatch = True
                try:
                    yield
                except BaseException:
                    self._isInBatch = False
                    self._rollback()
                    raise
                self._isInBatch = False
                try:
                    self._execute("COMMIT").close()
                    if self._files is not None:
                        self._files.commit()
                except Exception as error:
                    failure = error
                    self._rollback()
        if failure is not None:
            self._report(failure)

    @contextmanager
    def _readTransaction(self) -> Iterator[None]:
        """
        Run multiple reads in a single transaction.

        Each statement outside of a transaction acquires and releases the read lock of the database,
        which is a large part of the cost of a query. A transaction acquires the lock only once.
        """
        if self._isInBatch:
            # Already within the transaction of the batch
            yield
            return
        self._execute("BEGIN").close()
        try:
            yield
            self._execute("COMMIT").close()
        except BaseException:
            # Nothing was modified, so the cached ids don't need to be reloaded
            self._ignoringErrors("ROLLBACK")
            raise

    # MARK: Ids

    def _node(self, path: Path) -> _IdNode | None:
        """ Get the node of a path, if it exists """
        current = self._root
        for component in path:
            child = current.children.get(component)
            if child is None:
                return None
            current = child
        return current

    def _child(self, name: str, parent: _IdNode) -> _IdNode:
        """
        Get the child of a node, and create it if needed.

        New nodes are inserted into the `ids` table, so this must be called within a transaction.
        """
        child = parent.children.get(name)
        if child is not None:
            return child
        id = self._largestId + 1
        self._execute("INSERT INTO ids (id, parent, name) VALUES (?, ?, ?)", (id, parent.id, name)).close()
        self._largestId = id
        child = _IdNode(id)
        parent.children[name] = child
        return child

    # MARK: Reading

    def tree(self, path: Path, start: Timestamp | None, end: Timestamp | None, depth: int | None, limit: int | None) -> SampleTree:
        """
        Read the samples of a path and its descendants.

        Returns
        -------
        The samples, or an empty tree if the path doesn't exist
        """
        node = self._node(path)
        if node is None:
            return SampleTree()
        query = SampleQuery(self._connection, start, end, limit, self._encoding, self._files)
        try:
            # A single node needs only one query, which runs in an implicit transaction
            if (depth is not None and depth <= 0) or not node.children:
                return self._treeOf(node, depth, query)
            with self._readTransaction():
                return self._treeOf(node, depth, query)
        except sqlite3.Error as error:
            raise _convert(error) from error

    def _treeOf(self, node: _IdNode, depth: int | None, query: SampleQuery) -> SampleTree:
        """ Recursively read the samples of a node and its children, up to the given depth """
        samples = query.samples(node.id)
        if depth is not None and depth <= 0:
            return SampleTree(samples)
        childDepth = None if depth is None else depth - 1
        children = {name: self._treeOf(child, childDepth, query) for name, child in node.children.items()}
        return SampleTree(samples, children)

    # MARK: Writing

    def accept(self, tree: SampleTree, path: Path) -> None:
        """
        Save a tree of samples in a single transaction.

        Samples with the same path and timestamp as an existing sample replace it.
        """
        try:
            with self._transaction():
                # The nodes along the path are only created if the tree contains samples
                def resolve() -> _IdNode:
                    node = self._root
                    for component in path:
                        node = self._child(component, node)
                    return node
                self._save(tree, resolve)
        except sqlite3.Error as error:
            raise _convert(error) from error

    def _save(self, tree: SampleTree, resolve: Callable[[], _IdNode]) -> None:
        """
        Save a tree at a node.

        `resolve` gets the node of the tree. It's only called if the tree contains samples, so that no empty nodes are created.
        """
        # Resolve the node lazily and at most once, either for the samples or the first child with samples
        resolved: _IdNode | None = None

        def node() -> _IdNode:
            nonlocal resolved
            if resolved is None:
                resolved = resolve()
            return resolved

        samples = tree.samples
        if samples:
            id = node().id
            for sample in samples:
                time = referenceInterval(sample.time)
                code, stored = self._bind(sample.value, time, id)
                self._execute(_INSERT_VALUE, (id, time, code, stored)).close()
        for name, child in tree.children.items():
            self._save(child, lambda name=name: self._child(name, node()))

    def _bind(self, value: Value, time: float, id: int) -> tuple[int, Any]:
        """
        Get the type and the value to store for a sample.

        Large values of the selected types are written to a file.
        The file of a replaced value is removed when the transaction is committed.
        """
        storedType = StoredType.of(value)
        files = self._files
        if files is None:
            return int(storedType), bindableValue(value, self._encoding)
        # `INSERT OR REPLACE` doesn't report the replaced row, so its file is selected before.
        # This is needed for all types, since the value may have been stored with other selected types.
        existing = self._fetchOne(_SELECT_FILE, (id, time))
        if existing is not None:
            files.remove(existing[0])
        # Types which can't be stored in files have no option
        option = storedType.fileOption
        if not option or (files.types & option) != option:
            return int(storedType), bindableValue(value, self._encoding)
        match storedType:
            case StoredType.DATA:
                content = value.value
                assert isinstance(content, bytes)
            case StoredType.STRING:
                text = value.value
                assert isinstance(text, str)
                content = text.encode("utf-8")
                # Short strings stay readable in the database
                if len(content) < files.minimumSize:
                    return int(storedType), text
            case _:
                # The size is only known after encoding, so the encoded content is bound directly if it's small
                content = self._encoding.encodeValueContent(value)
        if len(content) < files.minimumSize:
            return int(storedType), content
        return storedType.fileCode, files.write(content)

    # MARK: Deleting

    def delete(self, path: Path, start: Timestamp | None, end: Timestamp | None, depth: int | None, limit: int | None) -> None:
        """
        Delete the samples of a path and its descendants in a single transaction.

        Descendants of `path` which no longer contain any samples are removed from the `ids` table.
        The interval and sort order follow the rules of `tree()`.
        """
        node = self._node(path)
        if node is None:
            return
        # A limit of zero deletes no samples
        if limit is not None and limit <= 0:
            return
        try:
            with self._transaction():
                changes = 0
                if limit is not None:
                    # Delete exactly the samples that a read with the same parameters would return
                    query = SampleQuery(self._connection, start, end, limit, self._encoding, self._files)
                    changes = self._deleteLimited(node, depth, query)
                else:
                    bounds = TimeBounds.of(start, end)
                    changes = self._deleteInterval(node, depth, bounds)
                # Nodes only become empty when values are deleted, and only children are removed
                if changes > 0 and (depth is None or depth > 0):
                    self._removeEmptyChildren(node, depth)
        except sqlite3.Error as error:
            raise _convert(error) from error

    def _deleteInterval(self, node: _IdNode, depth: int | None, bounds: TimeBounds) -> int:
        """ Recursively delete the samples of a node and its children in an interval, up to the given depth """
        parameters = (node.id, bounds.lower, bounds.upper)
        if self._files is not None:
            # The files are removed when the transaction is committed
            select = _SELECT_FILES_REVERSED if bounds.isReversed else _SELECT_FILES
            for (name,) in self._execute(select, parameters).fetchall():
                self._files.remove(name)
        cursor = self._execute(_DELETE_VALUES_REVERSED if bounds.isReversed else _DELETE_VALUES, parameters)
        changes = cursor.rowcount
        cursor.close()
        if depth is not None and depth <= 0:
            return changes
        childDepth = None if depth is None else depth - 1
        for child in node.children.values():
            changes += self._deleteInterval(child, childDepth, bounds)
        return changes

    def _deleteLimited(self, node: _IdNode, depth: int | None, query: SampleQuery) -> int:
        """ Recursively delete the first samples of a node and its children (in the sort order of the query), up to the given depth """
        changes = 0
        # Select the times first, since rows shouldn't be deleted while the select statement is stepping through them
        for time in query.times(node.id):
            if self._files is not None:
                # The file is removed when the transaction is committed
                existing = self._fetchOne(_SELECT_FILE, (node.id, time))
                if existing is not None:
                    self._files.remove(existing[0])
            cursor = self._execute(_DELETE_VALUE, (node.id, time))
            changes += cursor.rowcount
            cursor.close()
        if depth is not None and depth <= 0:
            return changes
        childDepth = None if depth is None else depth - 1
        for child in node.children.values():
            changes += self._deleteLimited(child, childDepth, query)
        return changes

    def _removeEmptyChildren(self, node: _IdNode, depth: int | None) -> None:
        """
        Remove all descendants of a node that don't contain any values in their sub-tree.

        The node itself is kept, which mirrors the behaviour of the in-memory storage.
        """
        childDepth = None if depth is None else depth - 1
        for name, child in list(node.children.items()):
            # Process the children first, so that a node whose children were all removed can be removed as well
            if childDepth is None or childDepth > 0:
                self._removeEmptyChildren(child, childDepth)
            if child.children or self._hasValues(child):
                continue
            self._execute("DELETE FROM ids WHERE id = ?", (child.id,)).close()
            del node.children[name]

    def _hasValues(self, node: _IdNode) -> bool:
        """ Check if a node has any samples, ignoring its children """
        row = self._fetchOne(_HAS_VALUES, (node.id,))
        return bool(row and row[0])

    # MARK: Files

    def removeUnreferencedFiles(self) -> int:
        """
        Delete all files in the file directory which are not referenced by the database.

        Unreferenced files remain if the process ends during a write or delete,
        or if a file can't be deleted. Files of the current batch are kept.

        Returns
        -------
        The number of deleted files, or `0`, if no file directory is configured
        """
        if self._files is None:
            return 0
        referenced = {row[0] for row in self._execute(_SELECT_ALL_FILES).fetchall()}
        return self._files.removeFiles(referenced)


def _convert(error: sqlite3.Error) -> SQLiteError:
    """ Convert an error of the `sqlite3` module """
    code = getattr(error, "sqlite_errorcode", None)
    return SQLiteError(code if code is not None else -1, str(error))


def _convertAny(error: Exception) -> Exception:
    """ Convert errors of the `sqlite3` module, and keep all others """
    return _convert(error) if isinstance(error, sqlite3.Error) else error
