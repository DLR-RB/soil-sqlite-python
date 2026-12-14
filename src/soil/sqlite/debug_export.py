"""
Live debug exporter for soil-sqlite-python.

Provides automatic file-system mirroring of database contents for debugging.
Creates a live folder structure that updates on every write operation.

Example
-------
>>> from soil.sqlite import SQLiteStorage, DebugExporter
>>>
>>> # Create storage with live debug export
>>> storage = SQLiteStorage("my_database.sqlite")
>>> debug = DebugExporter(storage, output_dir="./debug_output")
>>>
>>> # Now every accept() call automatically updates the files
>>> debug.accept(tree, Path("sensor", "temperature"))
"""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path as FsPath
from typing import Any

from soil.data import Path, Sample, SampleTree, Value, ValueType


class DebugExporter:
    """
    Live debug exporter that mirrors database contents to the file system.

    Creates a folder structure matching the SOIL path hierarchy, with each
    leaf node containing a data.csv file with all samples.

    Parameters
    ----------
    storage : SQLiteStorage
        The underlying storage to wrap and monitor.
    output_dir : str | FsPath
        Directory where debug files will be written.
    format : str, optional
        Output format: "csv" or "json" (default: "csv").
    include_metadata : bool, optional
        Include metadata file with path info (default: True).

    Example
    -------
    >>> storage = SQLiteStorage("data.sqlite")
    >>> debug = DebugExporter(storage, "./debug")
    >>> # Every write now updates files automatically
    >>> debug.accept(tree, Path("sensor", "temp"))
    """

    def __init__(
        self,
        storage: Any,  # SQLiteStorage
        output_dir: str | FsPath,
        format: str = "csv",
        include_metadata: bool = True
    ) -> None:
        """
        Create a live debug exporter.

        Parameters
        ----------
        storage : SQLiteStorage
            The underlying storage to wrap.
        output_dir : str | FsPath
            Output directory for debug files.
        format : str, optional
            Output format: "csv" or "json".
        include_metadata : bool, optional
            Include metadata.json files.
        """
        self._storage = storage
        self._output_dir = FsPath(output_dir)
        self._format = format.lower()
        self._include_metadata = include_metadata

        # Create output directory
        self._output_dir.mkdir(parents=True, exist_ok=True)

        # Track which paths we've exported
        self._exported_paths: set[tuple[str, ...]] = set()

    def accept(self, tree: SampleTree, path: Path = Path()):
        """
        Store a tree and update debug files.

        Parameters
        ----------
        tree : SampleTree
            The tree to store.
        path : Path
            The path where the tree should be stored.
        """
        # Store in database
        request = self._storage.accept(tree, path)

        # Update debug files
        self._update_debug_files(path)
        return request

    def _update_debug_files(self, changed_path: Path) -> None:
        """
        Update all affected debug files after a change.

        Parameters
        ----------
        changed_path : Path
            The path that was modified.
        """
        # Get all paths from storage by walking the tree
        self._export_all_paths()

    def _export_all_paths(self) -> None:
        """Export all paths in the database to files."""
        tree = self._storage.treeSync()
        self._export_tree_recursive(FsPath(self._output_dir), [], tree)

    def _export_tree_recursive(
        self,
        dir_path: FsPath,
        path_components: list[str],
        tree: SampleTree,
    ) -> None:
        """
        Recursively export the tree structure.

        Parameters
        ----------
        dir_path : FsPath
            Current directory path.
        path_components : list[str]
            Current path components.
        tree : SampleTree
            The tree at the current path.
        """
        # The storage returns the newest sample first, the files start with the oldest
        samples = sorted(tree.samples, key=lambda sample: sample.time)

        if samples:
            if self._format == "json":
                self._write_json_file(dir_path / "data.json", samples)
            else:
                self._write_csv_file(dir_path / "data.csv", samples)

        # Write metadata only for leaf nodes (nodes with samples)
        if self._include_metadata and (samples or not tree.children):
            self._write_metadata_file(dir_path, Path(path_components), len(samples))

        for component in sorted(tree.children):
            child_dir = dir_path / component
            child_dir.mkdir(exist_ok=True)
            self._export_tree_recursive(
                child_dir,
                path_components + [component],
                tree.children[component],
            )

    def _write_csv_file(self, file_path: FsPath, samples: list[Sample]) -> None:
        """
        Write samples to a CSV file.

        Parameters
        ----------
        file_path : FsPath
            Output file path.
        samples : list[Sample]
            Samples to write.
        """
        with open(file_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "timestamp_iso", "type", "value"])

            for sample in samples:
                ts = sample.time.timeIntervalSince1970 if sample.time else 0
                ts_iso = datetime.fromtimestamp(ts, tz=UTC).isoformat()
                value = self._format_value(sample.value)
                writer.writerow([
                    ts,
                    ts_iso,
                    sample.value.type.name,
                    value
                ])

    def _write_json_file(self, file_path: FsPath, samples: list[Sample]) -> None:
        """
        Write samples to a JSON file.

        Parameters
        ----------
        file_path : FsPath
            Output file path.
        samples : list[Sample]
            Samples to write.
        """
        data = []
        for sample in samples:
            ts = sample.time.timeIntervalSince1970 if sample.time else 0
            ts_iso = datetime.fromtimestamp(ts, tz=UTC).isoformat()
            data.append({
                "timestamp": ts,
                "timestamp_iso": ts_iso,
                "type": sample.value.type.name,
                "value": self._format_value(sample.value)
            })

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def _write_metadata_file(
        self,
        dir_path: FsPath,
        path: Path,
        sample_count: int
    ) -> None:
        """
        Write metadata file for a path.

        Parameters
        ----------
        dir_path : FsPath
            Directory to write metadata to.
        path : Path
            The SOIL path.
        sample_count : int
            Number of samples at this path.
        """
        metadata = {
            "path": "/".join(str(c) for c in path),
            "sample_count": sample_count,
            "last_updated": datetime.now(UTC).isoformat()
        }

        with open(dir_path / "metadata.json", "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)

    def _format_value(self, value: Value) -> str:
        """
        Format a SOIL value for display.

        Parameters
        ----------
        value : Value
            The value to format.

        Returns
        -------
        str
            Formatted value string.
        """
        if value.type == ValueType.NONE:
            return "null"
        elif value.type == ValueType.INTEGER:
            return str(value.intValue)
        elif value.type == ValueType.DOUBLE:
            return f"{value.doubleValue:.6g}"
        elif value.type == ValueType.STRING:
            return value.stringValue or ""
        elif value.type == ValueType.DATA:
            data = value.dataValue
            if data:
                return f"<{len(data)} bytes>"
            return "<empty>"
        elif value.type == ValueType.PATH:
            return "/".join(str(c) for c in value.pathValue or [])
        elif value.type == ValueType.LIST:
            items = value.listValue
            if items:
                return f"[{len(items)} items]"
            return "[]"
        elif value.type == ValueType.MAP:
            entries = value.mapValue
            if entries:
                return f"{{{len(entries)} entries}}"
            return "{}"
        return str(value)

    async def tree(self, *args, **kwargs):
        """Delegate tree() calls to underlying storage."""
        return await self._storage.tree(*args, **kwargs)

    def treeSync(self, *args, **kwargs):
        """Delegate treeSync() calls to underlying storage."""
        return self._storage.treeSync(*args, **kwargs)

    async def samples(self, *args, **kwargs):
        """Delegate samples() calls to underlying storage."""
        return await self._storage.samples(*args, **kwargs)

    async def currentSample(self, *args, **kwargs):
        """Delegate currentSample() calls to underlying storage."""
        return await self._storage.currentSample(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """
        Delete and update debug files.

        Delegates to underlying storage, then refreshes all files.
        """
        request = self._storage.delete(*args, **kwargs)
        self._export_all_paths()
        return request

    def close(self) -> None:
        """Close the underlying storage."""
        self._storage.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
