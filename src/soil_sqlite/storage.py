"""
SQLite storage implementation for SOIL.

Provides a thread-safe SQLite-backed storage for SOIL trees and samples,
compatible with the Swift soil-sqlite-swift library.
"""

from __future__ import annotations

import sqlite3
import threading
from typing import Callable

from soil.data import Path, Sample, SampleTree, Timestamp

from .encoding import BlobEncoding, JsonEncoding
from .error import SQLiteErrorHandler, SQLiteOperation
from .path_table import PathTable, Node
from .samples_table import SamplesTable
from . import schema


class SQLiteStorage:
    """
    A SQLite database for storing SOIL trees and samples.

    Thread-safe implementation using internal locking.

    Parameters
    ----------
    file_path : str
        Path to the SQLite database file.
    encoding : BlobEncoding | None, optional
        Encoding for complex values. Defaults to JsonEncoding().
        Note: This parameter is kept for API compatibility but
        the internal encoding is always JsonEncoding for cross-compat.

    Examples
    --------
    >>> storage = SQLiteStorage("my_database.sqlite")
    >>> tree = SampleTree.of_value(Value.integer(42), path=["sensor", "temp"])
    >>> storage.accept(tree, Path("sensor"))
    >>> result = storage.tree(Path("sensor"))
    """

    def __init__(
        self,
        file_path: str,
        encoding: BlobEncoding | None = None
    ) -> None:
        """
        Create or open a SQLite database.

        Parameters
        ----------
        file_path : str
            Path to the SQLite database file.
        encoding : BlobEncoding | None, optional
            Encoding for complex values (ignored, kept for API compat).
        """
        self._file_path = file_path
        self._lock = threading.Lock()

        # Connect and initialize
        self._conn = sqlite3.connect(file_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

        # Initialize schema
        schema.init_schema(self._conn)

        # Error handler
        self._error_handler: SQLiteErrorHandler | None = None

        # Initialize tables
        self._paths = PathTable(self._conn, self._error_handler)
        self._samples = SamplesTable(self._conn, self._error_handler)

    @classmethod
    def from_connection(
        cls,
        conn: sqlite3.Connection,
        encoding: BlobEncoding | None = None
    ) -> SQLiteStorage:
        """
        Create a storage from an existing database connection.

        Parameters
        ----------
        conn : sqlite3.Connection
            The database connection.
        encoding : BlobEncoding | None, optional
            Encoding for complex values (ignored).

        Returns
        -------
        SQLiteStorage
            A new storage instance.
        """
        # Create instance without calling __init__
        instance = cls.__new__(cls)
        instance._file_path = ":memory:"
        instance._lock = threading.Lock()
        instance._conn = conn
        instance._error_handler = None
        instance._paths = PathTable(conn, None)
        instance._samples = SamplesTable(conn, None)
        return instance

    def set_error_handler(self, handler: SQLiteErrorHandler | None) -> None:
        """
        Set the error handler callback.

        Parameters
        ----------
        handler : SQLiteErrorHandler | None
            The error handler callback, or None to disable.
        """
        self._error_handler = handler
        # Update tables
        self._paths.error_handler = handler
        self._samples.error_handler = handler

    def accept(self, tree: SampleTree, path: Path) -> None:
        """
        Store a tree at a path.

        Saves all samples in the tree recursively, creating path entries
        as needed. Uses best-effort semantics: individual failures are
        reported to the error handler but don't stop the operation.

        Parameters
        ----------
        tree : SampleTree
            The tree to store.
        path : Path
            The path where the tree should be stored.
        """
        with self._lock:
            try:
                self._accept(tree, path)
                self._conn.commit()
            except Exception as e:
                if self._error_handler:
                    self._error_handler(
                        SQLiteOperation.TRANSACTION,
                        path,
                        None,
                        e
                    )
                self._conn.rollback()

    def _accept(self, tree: SampleTree, path: Path) -> None:
        """Internal recursive accept implementation."""
        # Get or create the node for this path
        node = self._paths.get_node(path)

        # Save samples at this node
        if tree.samples:
            self._samples.upsert(node.id, tree.samples)

        # Recurse into children
        for component, child_tree in tree.children.items():
            child_path = path.appending(component)
            self._accept(child_tree, child_path)

    def tree(
        self,
        path: Path,
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        depth: int | None = None,
        limit_per_node: int | None = None
    ) -> SampleTree:
        """
        Get a tree at a path within a time range.

        Parameters
        ----------
        path : Path
            The path to retrieve.
        start : Timestamp | None, optional
            Start of time range (exclusive). None means from beginning.
        end : Timestamp | None, optional
            End of time range (inclusive). None means to end.
        depth : int | None, optional
            Maximum depth to retrieve. None means unlimited.
        limit_per_node : int | None, optional
            Maximum samples per node. None means no limit.

        Returns
        -------
        SampleTree
            The retrieved tree. Returns an empty tree if the path
            doesn't exist.
        """
        with self._lock:
            try:
                return self._tree(path, start, end, depth, limit_per_node)
            except Exception as e:
                if self._error_handler:
                    self._error_handler(
                        SQLiteOperation.READ_SAMPLES,
                        path,
                        None,
                        e
                    )
                return SampleTree()

    def _tree(
        self,
        path: Path,
        start: Timestamp | None,
        end: Timestamp | None,
        depth: int | None,
        limit_per_node: int | None
    ) -> SampleTree:
        """Internal recursive tree retrieval."""
        # Get existing node
        node = self._paths.get_existing_node(path)
        if node is None:
            return SampleTree()

        # Get samples at this node
        samples = self._samples.get_samples(
            node.id, start, end, limit_per_node
        )

        # Check depth limit
        if depth is not None and depth <= 0:
            return SampleTree(samples)

        # Get children
        children_data = self._paths.fetch_children(node)
        children: dict[str, SampleTree] = {}

        # Calculate child depth
        child_depth = None if depth is None else depth - 1

        for component, child_id in children_data.items():
            child_path = path.appending(component)
            child_tree = self._tree(
                child_path, start, end, child_depth, limit_per_node
            )
            children[component] = child_tree

        return SampleTree(samples, children)

    def delete(
        self,
        path: Path,
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        depth: int | None = None
    ) -> None:
        """
        Delete samples at a path within a time range.

        Uses best-effort semantics: individual failures are reported
        to the error handler but don't stop the operation.

        Parameters
        ----------
        path : Path
            The path to delete from.
        start : Timestamp | None, optional
            Start of time range (exclusive). None means from beginning.
        end : Timestamp | None, optional
            End of time range (inclusive). None means to end.
        depth : int | None, optional
            Maximum depth to delete. None means unlimited.
        """
        with self._lock:
            try:
                self._delete(path, start, end, depth)
                self._conn.commit()
            except Exception as e:
                if self._error_handler:
                    self._error_handler(
                        SQLiteOperation.TRANSACTION,
                        path,
                        None,
                        e
                    )
                self._conn.rollback()

    def _delete(
        self,
        path: Path,
        start: Timestamp | None,
        end: Timestamp | None,
        depth: int | None
    ) -> None:
        """Internal recursive delete implementation."""
        # Get existing node
        node = self._paths.get_existing_node(path)
        if node is None:
            # Nothing to delete
            return

        # Delete samples at this node
        self._samples.delete(node.id, start, end)

        # Check depth limit
        if depth is not None and depth <= 0:
            return

        # Get children
        children_data = self._paths.fetch_children(node)

        # Calculate child depth
        child_depth = None if depth is None else depth - 1

        # Recurse into children
        for component, child_id in children_data.items():
            child_path = path.appending(component)
            self._delete(child_path, start, end, child_depth)

    def current_sample(self, path: Path) -> Sample | None:
        """
        Get the current sample at a path.

        The current sample is the one with the latest timestamp
        that is not in the future.

        Parameters
        ----------
        path : Path
            The path to query.

        Returns
        -------
        Sample | None
            The current sample, or None if no samples exist.
        """
        with self._lock:
            node = self._paths.get_existing_node(path)
            if node is None:
                return None
            return self._samples.get_current_sample(node.id)

    def samples(
        self,
        path: Path,
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        limit: int | None = None
    ) -> list[Sample]:
        """
        Get samples at a path within a time range.

        Parameters
        ----------
        path : Path
            The path to query.
        start : Timestamp | None, optional
            Start of time range (exclusive).
        end : Timestamp | None, optional
            End of time range (inclusive).
        limit : int | None, optional
            Maximum number of samples to return.

        Returns
        -------
        list[Sample]
            The samples in the range.
        """
        with self._lock:
            node = self._paths.get_existing_node(path)
            if node is None:
                return []
            return self._samples.get_samples(node.id, start, end, limit)

    def close(self) -> None:
        """Close the database connection."""
        with self._lock:
            self._conn.close()

    def __enter__(self) -> SQLiteStorage:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
