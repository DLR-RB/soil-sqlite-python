from enum import Enum


class SQLiteLockingMode(Enum):
    """
    The access of other connections to the database file while it's opened by a storage.
    """

    NORMAL = "normal"
    """
    Other connections (e.g. the `sqlite3` command line tool) can read the database while it's open.

    Each transaction acquires and releases a file lock, and uses shared memory to coordinate with other connections.
    """

    EXCLUSIVE = "exclusive"
    """
    The storage locks the database file while it's open, so that no other connection can read or write it.

    This avoids the cost of the file locks and the shared memory of each transaction.
    Opening the same file again (e.g. with a second storage, or another tool) fails with `SQLITE_BUSY` (code 5)
    until the storage is closed.
    """
