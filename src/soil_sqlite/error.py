"""
Error handling for soil-sqlite-python.

Follows the SOIL layer rule: core library stays silent,
user-facing APIs fail visibly via error handler callback.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Callable, Protocol

from soil.data import Path


class SQLiteOperation(Enum):
    """Types of operations that can fail in SQLite storage."""

    # Write operations
    WRITE_SAMPLES = auto()
    WRITE_PATH = auto()

    # Read operations
    READ_SAMPLES = auto()
    READ_PATH = auto()

    # Delete operations
    DELETE_SAMPLES = auto()

    # Transaction handling
    TRANSACTION = auto()

    # Path information (lookup/creation)
    PATH_INFO = auto()


@dataclass
class SQLiteErrorContext:
    """Context information for an error."""

    operation: SQLiteOperation
    """The operation that failed."""

    path: Path | None
    """The path being operated on, if any."""

    path_id: int | None
    """The integer path ID, if known."""

    error: Exception
    """The underlying exception."""


class SQLiteErrorHandler(Protocol):
    """
    Protocol for error handlers.

    Error handlers are called when an operation fails. The handler
    can log, ignore, or re-raise the error.
    """

    def __call__(
        self,
        operation: SQLiteOperation,
        path: Path | None,
        path_id: int | None,
        error: Exception
    ) -> None:
        """
        Handle an error.

        Parameters
        ----------
        operation : SQLiteOperation
            The operation that failed.
        path : Path | None
            The path being operated on, if any.
        path_id : int | None
            The integer path ID, if known.
        error : Exception
            The underlying exception.
        """
        ...
