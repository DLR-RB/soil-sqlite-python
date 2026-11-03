# SQLite storage for SOIL in Python

A SQLite-backed persistence layer for [SOIL](https://gitlab.gsoc.dlr.de/gitlab/rb/mit/mcs/luna/soil/soil-documentation) trees and samples, written in Python.

This is the Python equivalent of the Swift [`soil-sqlite-swift`](https://gitlab.gsoc.dlr.de/gitlab/rb/mit/mcs/luna/soil/soil-sqlite-swift) library. The two libraries read and write the **same SQLite file format**: a database file written by the Swift library can be opened and read by this Python library, and vice versa.

The library builds on the data model from [`soil-core-python`](https://gitlab.gsoc.dlr.de/gitlab/rb/mit/mcs/luna/soil/soil-core-python), using the same `Value`, `Sample`, `SampleTree` and `Path` types from the `soil.data` package.

## Features

- Stores and retrieves SOIL `SampleTree`s in a SQLite database
- Supports all `Value` types: `null`, `integer`, `double`, `string`, `data`, `path`, `list` and `map`
- Millisecond-precision timestamps (stored as milliseconds since 1970)
- Upsert semantics: samples with the same timestamp for the same path overwrite each other
- Cross-compatible with the Swift `soil-sqlite-swift` library (same schema and encoding)
- Thread-safe via internal locking
- Best-effort error handling via an optional error handler callback

## Requirements

- Python ≥ 3.12
- [`soil-core-python`](https://gitlab.gsoc.dlr.de/gitlab/rb/mit/mcs/luna/soil/soil-core-python) (installed as a dependency)
- SQLite 3 (comes with the Python standard library `sqlite3`)

## Installation

Install from the repository (the `soil-core` dependency is resolved from GitLab in the default configuration):

```bash
uv sync
```

Import the package as `soil_sqlite`:

```python
from soil_sqlite import SQLiteStorage
from soil.data import Value, SampleTree, Path, Timestamp
```

## Usage

### Create a database

Specify a file path:

```python
storage = SQLiteStorage("my_database.sqlite")
```

Or open an existing database file without creating the schema:

```python
import sqlite3

conn = sqlite3.connect("existing_database.sqlite")
storage = SQLiteStorage.from_connection(conn)
```

The schema is created automatically on first use (`CREATE TABLE IF NOT EXISTS`), so opening an existing file written by the Swift library works out of the box.

### Store samples

Call `accept()` with a `SampleTree` rooted at a `Path`. The tree may have arbitrary depth and any number of samples per node.

```python
tree = SampleTree.ofValue(
    Value(23.5),
    timestamp=Timestamp.current(),
)
storage.accept(tree, Path(["environment", "temperature"]))
```

Values that share the same timestamp for the same path are overwritten via an `UPSERT` query.

### Retrieve samples

Use `tree()` to fetch a subtree within a time interval. The `depth` and `limit_per_node` parameters bound how far down and how many samples per node are returned.

```python
result = storage.tree(
    Path(["environment"]),
    start=Timestamp.fromTimeIntervalSince1970(0.0),
    end=Timestamp.fromTimeIntervalSince1970(3600.0),
)

# Inspect samples at a specific leaf
sample = storage.current_sample(Path(["environment", "temperature"]))
if sample is not None:
    print(sample.value, sample.time)
```

To list all samples at a single node:

```python
samples = storage.samples(Path(["environment", "temperature"]))
```

### Delete samples

Use `delete()` to remove samples at a path within a time interval.

```python
storage.delete(
    Path(["environment", "temperature"]),
    start=Timestamp.fromTimeIntervalSince1970(0.0),
    end=Timestamp.fromTimeIntervalSince1970(3600.0),
    depth=0,  # 0 = only this node, None = recurse into all descendants
)
```

### Error handling

The core library stays silent by design: it does **not** raise as control flow, does **not** log, and does **not** treat partial failures as fatal. Instead, an optional error handler is invoked for each failure, so callers decide whether to log, retry, or ignore. All operations (`accept`, `tree`, `delete`) are best-effort: if part of the request fails, the accessible data is still saved or returned, and the same request can be repeated safely.

```python
def on_error(operation, path, path_id, error):
    print(f"{operation} failed for {path}: {error}")

storage.set_error_handler(on_error)
```

The handler is called with:

- `operation` — the `SQLiteOperation` that failed (`READ_SAMPLES`, `WRITE_SAMPLES`, `DELETE_SAMPLES`, `TRANSACTION`, `PATH_INFO`, ...)
- `path` — the `Path` being operated on, if applicable
- `path_id` — the integer path ID, if known
- `error` — the underlying `Exception`

### Context manager

`SQLiteStorage` can be used as a context manager, which closes the underlying connection on exit:

```python
with SQLiteStorage("my_database.sqlite") as storage:
    storage.accept(SampleTree.ofValue(Value(1)), Path(["x"]))
```

## Cross-compatibility

The database file **is the contract**. The schema and the encoding of complex values are identical between the Swift and Python libraries, so files interoperate directly. The relevant pieces are:

- A `path` table that maps paths to integer IDs, and a `samples` table that stores one timestamped sample per row.
- Simple values (`integer`, `double`, `string`, `data`) are stored in dedicated columns; complex values (`path`, `list`, `map`) are stored in a `data_value` BLOB.
- The value `type` column uses integer IDs that match the `Soil.ValueType` enum.

Python writes complex values into the `data_value` BLOB using a portable, human-readable JSON format (see `src/soil_sqlite/encoding.py`), and can also read the JSON produced by the Swift library, enabling Python-to-Swift and Swift-to-Python interop for complex values.

## Internals

The database consists of two tables.

### Path table

The `path` table stores integer keys for all paths so that values can be stored efficiently in the `samples` table. Each path component is mapped to a unique integer.

The table contains three columns:

- The `id` (`INTEGER`) assigns an integer to the path
- The `component` (`TEXT`) indicates the name of the current node
- The `parent` (`INTEGER`) points to the row of the parent node

The root node is not stored in the table and has an `id` of `0`. Each top-level node therefore has `parent = 0`, allowing the `parent` column to be declared `NOT NULL` (saves a bit of storage). SQLite will automatically assign `id`s starting from `1`.

This structure has multiple benefits:

- Paths of arbitrary length can be stored
- No need to introduce path component delimiters like `.` or `/`, which could appear in path components and cause errors
- Children of nodes can be efficiently queried (by searching for all entries with the same `parent`)

### Samples table

The `samples` table stores the individual samples for all paths, one sample per row, indexed by their path ID.

The table contains a separate column for each data type:

- `path` (`INTEGER`) — reference to the `path` table
- `timestamp` (`INTEGER`) — milliseconds since 1970
- `type` (`INTEGER`) — value type ID
- `data_value` (`BLOB`) — complex values (as JSON)
- `integer_value` (`INTEGER`)
- `double_value` (`DOUBLE`)
- `string_value` (`TEXT`)

Notes:

- A `type` column specifies which value column is populated, and identifies complex types that are stored as a blob in `data_value`. The type IDs match the raw values of `soil.data.ValueType`.
- The `timestamp` is stored as an `INTEGER` containing the milliseconds since 1970. This is more efficient than storing a date string, and the integer format allows more robust upsert queries.
- A separate composite primary key of `path` and `timestamp` ensures the uniqueness of samples and speeds up queries by path.
- The table is created without a `ROW ID` (`WITHOUT ROWID`), since samples are indexed using `path` and `timestamp`.

## Development

Install the environment (which sets up the test dependencies):

```bash
uv sync
```

Run the tests:

```bash
uv run pytest tests/ -v
```

### Cross-language test vectors

The tests follow the cross-language test-vector pattern: they validate round-trips and the database schema, and they verify that the database file format can be produced and consumed in a language-neutral way. A reference database can be regenerated with:

```bash
uv run python tests/fixtures/generate_reference_db.py tests/fixtures/reference.sqlite
```

## License

See the SOIL project for licensing terms.
