# CHANGELOG

## 1.0.0

First stable release of the SQLite storage for SOIL in Python.

It matches the implementation and the database format of soil-sqlite-swift 1.0.0, and requires soil-core 1.0.0.
The package is imported as `soil.sqlite`, as part of the `soil` namespace package of soil-core.

- **Storage**: `SQLiteStorage`, a persistent SOIL `Storage` which keeps the full history of every path.
- **Large values**: `SQLiteFileStorage` stores large values in separate files, with configurable value types and minimum size.
- **Proxies**: storages for sub-paths with `storage(at)`, sharing a single database.
- **Batches**: `batch()` combines writes into a single transaction.
- **Encodings**: paths, lists and maps are stored with the encodings of `soil.encoding` (`BinaryEncoding` by default).
- **Locking**: optional exclusive locking of the database file with `SQLiteLockingMode`.
- **Debug export**: `DebugExporter` mirrors the content of a storage to CSV or JSON files.
- **Typing**: ships a `py.typed` marker.
