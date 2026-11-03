#!/usr/bin/env python3
"""
Demo: Live Debug Exporter

Shows how to use DebugExporter to automatically mirror database contents
to a file system folder structure for debugging.

The debug files are updated live on every write - no manual export needed!
"""

import os
import shutil

from soil.data import Path, Sample, SampleTree, Timestamp, Value

from soil_sqlite import SQLiteStorage, DebugExporter


def demo_debug_export() -> None:
    """
    Demonstrate live debug export to file system.

    Creates a folder structure like:
    debug_output/
    ├── garden/
    │   └── row1/
    │       └── sensor_a/
    │           ├── temperature/
    │           │   ├── data.csv
    │           │   └── metadata.json
    │           └── moisture/
    │               ├── data.csv
    │               └── metadata.json
    └── sensors/
        └── config/
            └── A1B2C3/
                ├── data.json
                └── metadata.json
    """
    print("=" * 60)
    print("SOIL SQLite Debug Exporter Demo")
    print("=" * 60)

    # Use a subdirectory with timestamp to avoid file lock issues
    import time
    timestamp = int(time.time() * 1000)
    debug_dir = os.path.join(os.path.dirname(__file__), f"debug_output_{timestamp}")

    # Use a fixed path for the demo database so we can inspect it
    db_path = os.path.join(os.path.dirname(__file__), f"demo_debug_{timestamp}.sqlite")

    # Wrap storage with DebugExporter
    storage = SQLiteStorage(db_path)
    debug = DebugExporter(
        storage,
        output_dir=debug_dir,
        format="csv",  # or "json"
        include_metadata=True
    )

    try:
        print(f"\n[Phase 1] Storing sensor data with live export...")
        print(f"  Database: {db_path}")
        print(f"  Debug output: {debug_dir}")

        # === Store sensor data ===
        # Garden row 1, sensor A - temperature
        temp_samples = [
            Sample(Value(22.5), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(23.1), Timestamp.fromTimeIntervalSince1970(2000.0)),
            Sample(Value(24.0), Timestamp.fromTimeIntervalSince1970(3000.0)),
        ]
        debug.accept(
            SampleTree(temp_samples),
            Path(["garden", "row1", "sensor_a", "temperature"])
        )
        print("  Stored temperature data -> debug files updated")

        # Garden row 1, sensor A - moisture
        moisture_samples = [
            Sample(Value(45.2), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(44.8), Timestamp.fromTimeIntervalSince1970(2000.0)),
            Sample(Value(46.1), Timestamp.fromTimeIntervalSince1970(3000.0)),
        ]
        debug.accept(
            SampleTree(moisture_samples),
            Path(["garden", "row1", "sensor_a", "moisture"])
        )
        print("  Stored moisture data -> debug files updated")

        # Garden row 2, sensor C
        debug.accept(
            SampleTree([Sample(Value(25.5), Timestamp.fromTimeIntervalSince1970(1000.0))]),
            Path(["garden", "row2", "sensor_c", "temperature"])
        )
        print("  Stored sensor_c data -> debug files updated")

        # Complex nested data: sensor configuration
        config_value = Value({
            "sensor_id": Value("A1B2C3"),
            "location": Value.path("garden", "row1", "sensor_a"),
            "calibration": Value([Value(0.98), Value(1.02), Value(0.99)]),
            "active": Value(1),
        })
        debug.accept(
            SampleTree.ofValue(config_value, Timestamp.fromTimeIntervalSince1970(1000.0)),
            Path(["sensors", "config", "A1B2C3"])
        )
        print("  Stored config data -> debug files updated")

        print("\n[Phase 2] Debug output structure:")
        print_tree(debug_dir, prefix="")

        print("\n[Phase 3] Sample file contents:")

        # Show temperature data
        temp_file = os.path.join(debug_dir, "garden", "row1", "sensor_a", "temperature", "data.csv")
        if os.path.exists(temp_file):
            print(f"\n  garden/row1/sensor_a/temperature/data.csv:")
            with open(temp_file, "r", encoding="utf-8") as f:
                for line in f:
                    print(f"    {line.rstrip()}")

        # Show metadata
        meta_file = os.path.join(debug_dir, "garden", "row1", "sensor_a", "temperature", "metadata.json")
        if os.path.exists(meta_file):
            print(f"\n  garden/row1/sensor_a/temperature/metadata.json:")
            with open(meta_file, "r", encoding="utf-8") as f:
                for line in f:
                    print(f"    {line.rstrip()}")

        # Show config data (complex value)
        config_file = os.path.join(debug_dir, "sensors", "config", "A1B2C3", "data.csv")
        if os.path.exists(config_file):
            print(f"\n  sensors/config/A1B2C3/data.csv:")
            with open(config_file, "r", encoding="utf-8") as f:
                for line in f:
                    print(f"    {line.rstrip()}")

    finally:
        # Explicitly close to release file handles
        debug.close()

    print("\n" + "=" * 60)
    print("Debug export complete!")
    print(f"Open {debug_dir} in your file explorer to browse.")
    print("=" * 60)


def print_tree(dir_path: str, prefix: str) -> None:
    """Print a directory tree structure."""
    try:
        entries = sorted(os.listdir(dir_path))
    except PermissionError:
        return

    dirs = [e for e in entries if os.path.isdir(os.path.join(dir_path, e))]
    files = [e for e in entries if os.path.isfile(os.path.join(dir_path, e))]

    for i, name in enumerate(dirs + files):
        is_last = (i == len(dirs) + len(files) - 1)
        # Use ASCII-safe characters for Windows compatibility
        marker = "+-- " if is_last else "+- "
        print(f"{prefix}{marker}{name}")

        child_path = os.path.join(dir_path, name)
        if os.path.isdir(child_path):
            extension = "    " if is_last else "|   "
            print_tree(child_path, prefix + extension)


if __name__ == "__main__":
    demo_debug_export()
