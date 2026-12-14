# SOIL SQLite in Python

[![CI](https://github.com/DLR-RB/soil-sqlite-python/actions/workflows/tests.yml/badge.svg)](https://github.com/DLR-RB/soil-sqlite-python/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE.txt)

A persistent [SOIL](https://github.com/DLR-RB/soil-core-python) storage based on SQLite,
with optional persistence of large data in separate files.

This is the Python equivalent of [`soil-sqlite-swift`](https://github.com/DLR-RB/soil-sqlite-swift).
Both libraries use the **same database format** (including the type codes, timestamps and ids),
so a database written by one library can be read by the other, as long as both use the same encoding for paths, lists and maps.

`SQLiteStorage` is a SOIL `Storage`, so it can replace `InMemoryStorage` without other changes.
Reads and writes are performed synchronously.

```python
from soil.data import Path, SampleTree, Value
from soil.sqlite import SQLiteStorage

storage = SQLiteStorage("my_database.sqlite")

storage.accept(SampleTree.ofValue(Value(42)), Path(["sensor", "value"]))
value = await storage.currentValue(Path(["sensor", "value"]))  # Value(42)
```

## Features

- The full history of every path, with timestamps preserved exactly
- Native SQLite types for primitive values (`INTEGER`, `REAL`, `TEXT`, `BLOB`, `NULL`)
- Arbitrary path components, including `/`, empty strings and any other UTF-8 text
- Proxy storages for sub-paths, sharing a single database
- Pluggable encodings for paths, lists and maps (compact binary by default)
- Batches to combine writes into a single transaction
- Large values in separate files (`SQLiteFileStorage`)
- Thread-safe, with optional exclusive locking of the database file
- No dependencies besides SOIL and the `sqlite3` module of Python

## Requirements

- Python ≥ 3.12
- [`soil-core`](https://github.com/DLR-RB/soil-core-python) ≥ 1.0.0

Import the package as `soil.sqlite`.

## Usage

### Opening a database

```python
# A database file, created if it doesn't exist
storage = SQLiteStorage("my_database.sqlite")

# A temporary in-memory database, e.g. for tests
temporary = SQLiteStorage()
```

Close the storage when it's no longer needed, or use it as a context manager:

```python
with SQLiteStorage("my_database.sqlite") as storage:
    storage.accept(SampleTree.ofValue(Value(1)), Path(["x"]))
```

### Reading and writing

The storage can be used like any other SOIL storage:

```python
storage.accept(SampleTree.ofValue(Value(42)), Path(["sensor", "value"]))

value = await storage.currentValue(Path(["sensor", "value"]))   # Value(42)
history = await storage.samples(Path(["sensor", "value"]))      # All samples, newest first
tree = await storage.tree(Path(["sensor"]), depth=1, limitPerNode=10)

storage.delete(Path(["sensor"]), start=None, end=None, depth=None, count=None)
```

`accept()` and `delete()` return a completed request, since the data is written synchronously.
`treeSync()` reads a tree without `await`.

Each path can only have one sample per timestamp: a sample with the same timestamp replaces the previous one.
After `delete()`, descendants of the path which no longer contain samples are removed.

### Errors

The functions of the storage don't raise errors, so errors are passed to an optional error handler.
A failed write is rolled back completely, and a failed read returns an empty tree.

```python
storage = SQLiteStorage("my_database.sqlite", errorHandler=lambda error: logger.error("Database error: %s", error))
```

The handler receives an `SQLiteStorageError` (`SQLiteError`, `InvalidValueError`, `UnsupportedSchemaVersionError`),
or the exception of the encoding. It is called outside of the internal lock, so it can safely access the storage.
Within a batch (see below), the lock is held by the batch, so the handler can only access the storage from the same thread.

Opening a database raises the errors directly.

### Batches

Each write is a separate transaction, which writes at least one page to the database file when it's committed.
Combining writes with `batch()` commits them in a single transaction, which is much faster:

```python
with storage.batch():
    storage.accept(SampleTree.ofValue(Value("Alice")), Path(["person", "name"]))
    storage.accept(SampleTree.ofValue(Value(30)), Path(["person", "age"]))
```

Within a batch, operations behave as if they were performed separately: reads observe all previous writes,
and a failed write is rolled back alone and reported to the error handler.
If the body raises an error, all changes of the batch are rolled back, and the error is raised again.
Batches apply to all proxies of the database, can be nested, and block other threads until they complete.

### Proxies

`storage(at:)` returns a storage which keeps all data below a sub-path, sharing the database:

```python
app = storage.storage(at=Path(["app"]))
app.accept(SampleTree.ofValue(Value(1)), Path(["a"]))  # Stored at ["app", "a"]
```

### Encodings

Paths, lists and maps are stored as `BLOB` using an encoding from `soil.encoding`:

| Encoding | Description |
| --- | --- |
| `BinaryEncoding` | Compact binary format, fastest and smallest (default) |
| `JsonEncoding` | JSON with type names, readable by other tools |
| `CompactJsonEncoding` | JSON with numeric type codes |

```python
from soil.encoding.json import JsonEncoding

storage = SQLiteStorage("my_database.sqlite", encoding=JsonEncoding())
```

Custom encodings implement `encodeValueContent(value)` and `decodeValueContent(data, valueType)`.
The encoding is not stored in the database, so a database must always be opened with the same encoding.

### Locking mode

By default, other connections (e.g. the `sqlite3` command line tool) can read the database while it's open.
If that's not needed, the storage can lock the file exclusively, which makes reads and small writes faster:

```python
storage = SQLiteStorage("my_database.sqlite", lockingMode=SQLiteLockingMode.EXCLUSIVE)
```

While the storage is open, any other attempt to open the file fails with `SQLiteError` (code 5, `SQLITE_BUSY`).
The ids are cached in memory, so the database file must not be modified by other connections while it is open.

### Large values

`SQLiteFileStorage` stores large values in separate files, and keeps the database small:

```python
from soil.sqlite import FileValueTypes, SQLiteFileStorage

storage = SQLiteFileStorage(
    "my_database.sqlite",
    directory="files",
    fileTypes=FileValueTypes.DATA | FileValueTypes.STRING,  # Default: DATA
    minimumFileSize=100_000,                               # Default: 100 kB
)
storage.accept(SampleTree.ofValue(Value(image)), Path(["camera", "image"]))  # Stored in a file
```

The `fileTypes` and `minimumFileSize` only apply to new values, existing files remain readable.
Files are created and deleted as part of the transactions of the database.
Use `removeUnreferencedFiles()` to delete files left behind by a crash.
The database and the directory must be used together: `SQLiteStorage` reports an error for each value stored in a file.

## Storage format

The database contains two tables: `ids` maps the nodes of the tree to integer ids,
and `values` contains the samples of each node.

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

The schema version `1` is stored in `PRAGMA user_version`. The `type` column uses the codes
`0` (null), `1` (integer), `2` (double), `3` (string), `4` (data), `5` (path), `6` (list) and `7` (map).
Values stored in files (by `SQLiteFileStorage`) use the code plus `100`, and store the name of the file as `TEXT`.

To convert the timestamps in SQL, add `978307200`:

```sql
SELECT datetime(time + 978307200, 'unixepoch'), type, value FROM "values" WHERE id = 3;
```

## Debug export

`DebugExporter` wraps a storage and mirrors its content to CSV or JSON files in a directory,
which is useful for inspecting the data during development (see `demo_debug_export.py`).

## Development

```bash
uv sync
uv run pytest tests/ -v
```

## Copyright and license

### Copyright

SOIL SQLite Implementation in Python (soil-core-python)

Copyright 2026 DLR - Deutsches Zentrum für Luft- und Raumfahrt e.V.

This product was developed at DLR - GSOC (German Space Operations Center at the German Aerospace Center DLR, https://www.dlr.de/).

### License

This repository is provided under the [MIT license](LICENSE.txt).

## Contributing

Contributions to this project are welcome.
You may open issues, fix or expand documentation, provide new functionality or create more and better tests.
If you have a minor contribution you can open a pull request right away.
For any major contribution please open an issue first or discuss with the repository maintainer.
Please also note that you need to fill out and sign a [contributor license agreement](SOIL%20Individual%20Contributor%20Agreement.pdf).
Also see [CONTRIBUTING.md](CONTRIBUTING.md), the [Code of Conduct](CODE_OF_CONDUCT.md) and the [Security Policy](SECURITY.md).
