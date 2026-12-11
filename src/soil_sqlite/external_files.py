from __future__ import annotations

import contextlib
import os
import uuid
from dataclasses import dataclass
from pathlib import Path as FilePath

from .file_types import FileValueTypes


@dataclass(frozen=True)
class FileMark:
    """ A position in the pending changes, used to roll back the changes of a savepoint """

    created: int
    removed: int


class ExternalFiles:
    """
    The files of large values, which are stored outside of the database.

    Each value is written to a new file with a unique name, which is stored in the `values` table instead of the data.
    Files are never modified, so a file always matches the committed row that refers to it.

    Files are created and removed outside of the SQLite transactions, so the changes are tracked until the transaction ends:
    - New files are written immediately, and deleted again if the transaction is rolled back.
    - Files of replaced or deleted values are only deleted when the transaction is committed.

    If the process ends before a transaction is completed, unreferenced files may remain,
    which can be removed with `removeUnreferencedFiles()`.

    The files are not thread-safe. All access must be synchronized by the database.
    """

    def __init__(self, directory: str | os.PathLike[str], types: FileValueTypes, minimumSize: int) -> None:
        """
        Use a directory for the files, and create it if needed.

        Raises
        ------
        OSError
            If the directory can't be created
        """
        self.directory = FilePath(directory)
        """ The directory containing the files """
        self.types = types
        """ The value types that are stored in files, if they are large enough """
        self.minimumSize = minimumSize
        """ The minimum size in bytes of values that are stored in files """
        self._created: list[str] = []
        """ The files written in the current transaction, which are deleted if it's rolled back """
        self._removed: list[str] = []
        """ The files of values replaced or deleted in the current transaction, which are deleted when it's committed """
        self.directory.mkdir(parents=True, exist_ok=True)

    # MARK: Files

    def write(self, data: bytes) -> str:
        """
        Write data to a new file, which is deleted again if the current transaction is rolled back.

        Returns
        -------
        str
            The name of the new file
        """
        name = str(uuid.uuid4()).upper()
        with open(self.directory / name, "xb") as file:
            file.write(data)
        self._created.append(name)
        return name

    def read(self, name: str) -> bytes:
        """ Read the data of a file """
        return (self.directory / name).read_bytes()

    def remove(self, name: str) -> None:
        """ Delete a file when the current transaction is committed """
        self._removed.append(name)

    def _delete(self, names: list[str]) -> None:
        """
        Delete files immediately, ignoring errors.

        Files that can't be deleted remain unreferenced, and can be removed with `removeUnreferencedFiles()`.
        """
        for name in names:
            with contextlib.suppress(OSError):
                (self.directory / name).unlink()

    # MARK: Transactions

    @property
    def mark(self) -> FileMark:
        """ The current position in the pending changes, to roll back to with `rollbackTo()` """
        return FileMark(len(self._created), len(self._removed))

    def commit(self) -> None:
        """ Delete the files of all values replaced or deleted in the committed transaction """
        self._delete(self._removed)
        self._created.clear()
        self._removed.clear()

    def rollback(self) -> None:
        """ Delete the files written in the rolled back transaction, and keep the files of replaced or deleted values """
        self._delete(self._created)
        self._created.clear()
        self._removed.clear()

    def rollbackTo(self, mark: FileMark) -> None:
        """ Undo the changes after a mark, when a savepoint is rolled back """
        self._delete(self._created[mark.created:])
        del self._created[mark.created:]
        del self._removed[mark.removed:]

    # MARK: Cleanup

    def removeFiles(self, exceptReferenced: set[str]) -> int:
        """
        Delete all files in the directory that are not referenced, and not part of the current transaction.

        Returns
        -------
        int
            The number of deleted files
        """
        # Files of the current transaction are still needed, if it is committed or rolled back
        pending = exceptReferenced.union(self._created, self._removed)
        unreferenced = [name for name in os.listdir(self.directory) if name not in pending]
        self._delete(unreferenced)
        return len(unreferenced)
