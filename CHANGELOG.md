# CHANGELOG

## 1.0.0

Matches the implementation and the database format of soil-sqlite-swift 1.0.0, and requires soil-core 1.0.0.

**Breaking changes**

- The database format changed to the `ids` and `values` tables of soil-sqlite-swift. Databases of version 0.1.0 are not compatible.
- Timestamps are stored as seconds since 2001-01-01, and primitive values use the native SQLite types.
- Paths, lists and maps are encoded with the encodings of `soil.encoding` (`BinaryEncoding` by default),
  instead of the previous JSON format. `BlobEncoding` and `JsonEncoding` of `soil_sqlite` were removed.
- `SQLiteStorage` is a synchronous `Storage` instead of an `Actor`. It takes `path`, `encoding`, `lockingMode` and `errorHandler`.
  The error handler receives a single exception. `SQLiteOperation`, `SQLiteErrorContext`, `from_connection()` and `set_error_handler()` were removed.
- `current_sample()` was removed, use `currentSample()` of the SOIL `Provider`. `tree()` and `samples()` are `async`, `treeSync()` reads synchronously.
- `delete()` takes the `count` parameter of the SOIL `Storage` instead of a plain `depth` limit.

**New**

- `SQLiteFileStorage`, which stores large values in separate files, with configurable value types and minimum size
- Proxy storages for sub-paths with `storage(at)`
- Batches with `batch()`
- Optional exclusive locking of the database file with `SQLiteLockingMode`
- `close()` and context manager support
