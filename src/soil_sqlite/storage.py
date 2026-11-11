"""
SQLite storage implementation for SOIL.

Provides a thread-safe SQLite-backed storage for SOIL trees and samples,
compatible with the Swift soil-sqlite-swift library.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, override

from soil.components import ObservableStorage
from soil.data import Path, Sample, SampleTree, Timestamp
from soil.requests import AsyncRequest, Request
from soil.subscriptions import SubscriptionTree
from soil.utils import Actor, queued, synchronized

from .encoding import BlobEncoding, JsonEncoding
from .error import SQLiteOperation
from .path_table import PathTable, Node
from .samples_table import SamplesTable
from . import schema

if TYPE_CHECKING:
    from soil.components import Receiver


class SQLiteStorage(Actor, ObservableStorage):
    """
    A SQLite database for storing SOIL trees and samples.

    Uses the Actor pattern for thread-safety and implements the SOIL
    ObservableStorage interface for subscriptions.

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
    >>> request = storage.accept(tree, Path("sensor"))
    >>> await request.wait()
    >>> result = await storage.tree(Path("sensor"))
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
        Actor.__init__(self)
        self._file_path = file_path

        # Connect and initialize
        self._conn = sqlite3.connect(file_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

        # Initialize schema
        schema.init_schema(self._conn)

        # Subscription support
        self._subscriptions = SubscriptionTree()
        self._receiver: Receiver | None = None

        # Initialize tables
        self._paths = PathTable(self._conn, None)
        self._samples = SamplesTable(self._conn, None)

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
        # Initialize Actor (required but we don't start the task since we'll use it directly)
        Actor.__init__(instance)
        instance._conn = conn
        instance._subscriptions = SubscriptionTree()
        instance._receiver = None
        instance._paths = PathTable(conn, None)
        instance._samples = SamplesTable(conn, None)
        return instance

    # MARK: Observable

    @synchronized
    async def setReceiver(self, receiver: Receiver | None) -> None:
        """
        Set the receiver for subscription data.

        Parameters
        ----------
        receiver : Receiver | None
            The receiver of data matching the subscription rules.
        """
        self._receiver = receiver

    async def getReceiver(self) -> Receiver | None:
        """
        Get the receiver for matching data.

        Returns
        -------
        Receiver | None
            The receiver, if set.
        """
        return self._receiver

    @synchronized
    async def include(
        self,
        path: Path,
        depth: int | None = None,
    ) -> None:
        """
        Include a path in the subscription.

        Parameters
        ----------
        path : Path
            The path to include.
        depth : int | None, optional
            The depth of the inclusion (None indicates the full sub-tree).
        """
        self._subscriptions.include(path, depth=depth)

    @synchronized
    async def exclude(
        self,
        path: Path,
        depth: int | None = None,
    ) -> None:
        """
        Exclude a path from the subscription.

        Parameters
        ----------
        path : Path
            The path to exclude.
        depth : int | None, optional
            The depth of the exclusion (None indicates the full sub-tree).
        """
        self._subscriptions.exclude(path, depth=depth)

    @synchronized
    async def deleteRules(
        self,
        path: Path,
        depth: int | None = None,
    ) -> None:
        """
        Delete subscription rules at a path.

        Parameters
        ----------
        path : Path
            The path for which to delete rules.
        depth : int | None, optional
            The depth of the deletion.
        """
        self._subscriptions.deleteRules(path, depth=depth)

    async def isSubscribed(self, path: Path) -> bool:
        """
        Check if a particular path is covered by the current subscription rules.

        Parameters
        ----------
        path : Path
            The path to check against the subscription rules.

        Returns
        -------
        bool
            True if the path matches.
        """
        return self._subscriptions.isSubscribed(path)

    async def reduce(self, tree: SampleTree, path: Path) -> SampleTree | None:
        """
        Use the subscription rules to remove all excluded parts of a tree.

        Parameters
        ----------
        tree : SampleTree
            The original tree to strip.
        path : Path
            The path of the tree in relation to the subscription tree.

        Returns
        -------
        SampleTree | None
            The reduced tree, if any inclusion rules match, otherwise None.
        """
        return self._subscriptions.reduce(tree, path)

    async def dataForReceiver(self, tree: SampleTree, path: Path) -> tuple[SampleTree, Path] | None:
        """
        Reduce a tree at a path to contain only the subscribed data.

        Parameters
        ----------
        tree : SampleTree
            The original tree to strip.
        path : Path
            The path of the tree in relation to the subscription tree.

        Returns
        -------
        tuple[SampleTree, Path] | None
            The reduced tree with a possible sub-path, if any inclusion rules match.
        """
        reduced = await self.reduce(tree, path)
        if reduced is None:
            return None
        subPath, subTree = reduced.containedTree()
        return subTree, path + subPath

    async def distribute(self, tree: SampleTree, path: Path) -> None:
        """
        Forward the tree and path if it matches the subscription rules.

        Parameters
        ----------
        tree : SampleTree
            The tree to distribute.
        path : Path
            The path of the tree.
        """
        if self._receiver is None:
            return
        data = await self.dataForReceiver(tree, path)
        if data is None:
            return
        subscribedTree, subscribedPath = data
        await self._receiver.accept(subscribedTree, subscribedPath).wait()

    # MARK: Storage

    @synchronized
    async def _accept(self, tree: SampleTree, path: Path) -> None:
        """Internal async implementation of accept."""
        await self._accept_impl(tree, path)

    async def _accept_impl(self, tree: SampleTree, path: Path) -> None:
        """Actual implementation - must be called from actor queue."""
        # Get or create the node for this path
        node = self._paths.get_node(path)

        # Save samples at this node
        if tree.samples:
            self._samples.upsert(node.id, tree.samples)

        # Recurse into children
        for component, child_tree in tree.children.items():
            child_path = path.appending(component)
            await self._accept_impl(child_tree, child_path)

    def accept(self, tree: SampleTree, path: Path) -> Request:
        """
        Store a tree at a path.

        Saves all samples in the tree recursively, creating path entries
        as needed.

        Parameters
        ----------
        tree : SampleTree
            The tree to store.
        path : Path
            The path where the tree should be stored.

        Returns
        -------
        Request
            A request handle to optionally wait until the data is stored.
        """
        return self._accept(tree, path)

    @queued(default=SampleTree())
    async def _tree(
        self,
        path: Path,
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        depth: int | None = None,
        limit_per_node: int | None = None
    ) -> SampleTree:
        """Internal async implementation of tree."""
        return await self._tree_impl(path, start, end, depth, limit_per_node)

    async def _tree_impl(
        self,
        path: Path,
        start: Timestamp | None,
        end: Timestamp | None,
        depth: int | None,
        limit_per_node: int | None
    ) -> SampleTree:
        """Actual implementation - must be called from actor queue."""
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
            child_tree = await self._tree_impl(
                child_path, start, end, child_depth, limit_per_node
            )
            children[component] = child_tree

        return SampleTree(samples, children)

    async def tree(
        self,
        path: Path,
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        depth: int | None = None,
        limitPerNode: int | None = None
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
        limitPerNode : int | None, optional
            Maximum samples per node. None means no limit.

        Returns
        -------
        SampleTree
            The retrieved tree. Returns an empty tree if the path
            doesn't exist.
        """
        return await self._tree(path, start, end, depth, limitPerNode)

    @synchronized
    async def _delete(
        self,
        path: Path,
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        depth: int | None = None
    ) -> None:
        """Internal async implementation of delete."""
        await self._delete_impl(path, start, end, depth)

    async def _delete_impl(
        self,
        path: Path,
        start: Timestamp | None,
        end: Timestamp | None,
        depth: int | None
    ) -> None:
        """Actual implementation - must be called from actor queue."""
        # Get existing node
        node = self._paths.get_existing_node(path)
        if node is None:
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
            await self._delete_impl(child_path, start, end, child_depth)

    def delete(
        self,
        path: Path = Path(),
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        depth: int | None = None
    ) -> Request:
        """
        Delete samples at a path within a time range.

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

        Returns
        -------
        Request
            A request handle to optionally wait until the operation completes.
        """
        return self._delete(path, start, end, depth)

    @override
    async def currentSample(self, path: Path = Path()) -> Sample | None:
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
        node = self._paths.get_existing_node(path)
        if node is None:
            return None
        return self._samples.get_current_sample(node.id)

    async def current_sample(self, path: Path) -> Sample | None:
        """Alias for currentSample (Python-style naming)."""
        return await self.currentSample(path)

    @override
    async def samples(
        self,
        path: Path = Path(),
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
        node = self._paths.get_existing_node(path)
        if node is None:
            return []
        return self._samples.get_samples(node.id, start, end, limit)

    async def sample(self, path: Path, time: Timestamp | None = None) -> Sample | None:
        """
        Get the sample at a path at a specific time.

        Parameters
        ----------
        path : Path
            The path to query.
        time : Timestamp | None, optional
            The time to query. None means current time.

        Returns
        -------
        Sample | None
            The sample, or None if no samples exist.
        """
        samples = await self.samples(path, start=None, end=time, limit=1)
        if not samples:
            return None
        return samples[0]

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    async def shutdown(self) -> None:
        """
        Shutdown the actor and close the database connection.
        """
        await Actor.shutdown(self)
        self.close()

    def __enter__(self) -> SQLiteStorage:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()