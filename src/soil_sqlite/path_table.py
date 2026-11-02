"""
Path table handling for soil-sqlite-python.

Manages integer IDs for paths in the tree, with an in-memory cache
backed by the "path" table.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from soil.data import Path

if TYPE_CHECKING:
    from .error import SQLiteErrorHandler


class Node:
    """
    A node in the path cache, representing a node in the stored tree.
    """

    def __init__(self, id: int, is_complete: bool = False) -> None:
        """
        Create a new node.

        Parameters
        ----------
        id : int
            The unique path ID from the path table.
        is_complete : bool, optional
            Whether the node has all children cached (default: False).
        """
        self.id = id
        self.children: dict[str, Node] = {}
        self.has_all_children_cached = is_complete


class PathTable:
    """
    Manages integer IDs for paths.

    Maintains an in-memory cache of the path hierarchy,
    lazily populated from the database.
    """

    def __init__(self, conn: sqlite3.Connection, error_handler: SQLiteErrorHandler | None = None) -> None:
        """
        Create a path table interface.

        Parameters
        ----------
        conn : sqlite3.Connection
            The database connection.
        error_handler : SQLiteErrorHandler | None, optional
            Error handler callback.
        """
        self.conn = conn
        self.error_handler = error_handler
        self.root = Node(id=0, is_complete=False)

    def get_or_create_id(self, path: Path) -> int:
        """
        Get the integer ID for a path, creating it if necessary.

        Parameters
        ----------
        path : Path
            The path to look up or create.

        Returns
        -------
        int
            The integer ID for the path.
        """
        node = self._get_or_create_node(path)
        return node.id

    def get_existing_id(self, path: Path) -> int | None:
        """
        Get the integer ID for a path if it exists.

        Parameters
        ----------
        path : Path
            The path to look up.

        Returns
        -------
        int | None
            The integer ID if the path exists, None otherwise.
        """
        node = self._get_existing_node(path)
        return node.id if node is not None else None

    def _get_or_create_node(self, path: Path) -> Node:
        """
        Traverse to a path, creating nodes as needed.

        Parameters
        ----------
        path : Path
            The path to traverse to.

        Returns
        -------
        Node
            The node at the path.
        """
        node = self.root
        for component in path:
            child = node.children.get(component)
            if child is None:
                # Look up or create in database
                child_id = self._lookup_or_insert(component, node.id)
                child = Node(id=child_id, is_complete=True)
                node.children[component] = child
            node = child
        return node

    def _get_existing_node(self, path: Path) -> Node | None:
        """
        Get an existing node for a path without creating.

        Parameters
        ----------
        path : Path
            The path to look up.

        Returns
        -------
        Node | None
            The node if it exists, None otherwise.
        """
        node = self.root
        for component in path:
            child = node.children.get(component)
            if child is None:
                # Try to fetch from database
                child_id = self._lookup(component, node.id)
                if child_id is None:
                    return None
                child = Node(id=child_id, is_complete=False)
                node.children[component] = child
            node = child
        return node

    def _lookup(self, component: str, parent_id: int) -> int | None:
        """
        Look up a child's ID in the database.

        Parameters
        ----------
        component : str
            The path component name.
        parent_id : int
            The parent node's ID.

        Returns
        -------
        int | None
            The child's ID if found, None otherwise.
        """
        cursor = self.conn.execute(
            "SELECT id FROM path WHERE component = ? AND parent = ?",
            (component, parent_id)
        )
        row = cursor.fetchone()
        return row[0] if row is not None else None

    def _lookup_or_insert(self, component: str, parent_id: int) -> int:
        """
        Look up a child's ID, inserting if not found.

        Parameters
        ----------
        component : str
            The path component name.
        parent_id : int
            The parent node's ID.

        Returns
        -------
        int
            The child's ID.
        """
        # Try lookup first
        existing = self._lookup(component, parent_id)
        if existing is not None:
            return existing

        # Insert new
        cursor = self.conn.execute(
            "INSERT OR IGNORE INTO path (component, parent) VALUES (?, ?)",
            (component, parent_id)
        )
        if cursor.rowcount == 0:
            # Row already existed, fetch it
            return self._lookup(component, parent_id) or 0

        # Get the new ID
        new_id = cursor.lastrowid
        return new_id or 0

    def fetch_children(self, node: Node) -> dict[str, int]:
        """
        Fetch all children of a node from the database.

        Parameters
        ----------
        node : Node
            The node to populate.

        Returns
        -------
        dict[str, int]
            Dictionary mapping component names to child IDs.
        """
        cursor = self.conn.execute(
            "SELECT component, id FROM path WHERE parent = ?",
            (node.id,)
        )
        children = {row[0]: row[1] for row in cursor.fetchall()}

        # Update cache
        for component, child_id in children.items():
            if component not in node.children:
                node.children[component] = Node(id=child_id, is_complete=False)

        node.has_all_children_cached = True
        return children

    def get_node(self, path: Path) -> Node:
        """
        Get or create the node for a path.

        This is the main entry point for the storage layer.

        Parameters
        ----------
        path : Path
            The path to get the node for.

        Returns
        -------
        Node
            The node for the path.
        """
        return self._get_or_create_node(path)

    def get_existing_node(self, path: Path) -> Node | None:
        """
        Get an existing node for a path without creating.

        Parameters
        ----------
        path : Path
            The path to look up.

        Returns
        -------
        Node | None
            The node if it exists, None otherwise.
        """
        return self._get_existing_node(path)
