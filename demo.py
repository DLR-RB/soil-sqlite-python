#!/usr/bin/env python3
"""
Demo script: SOIL Core Python with SQLite Storage

This demonstrates how to use soil-sqlite-python to persist SOIL data trees
to a SQLite database. The example shows:
1. Creating SOIL trees with various value types
2. Storing them via SQLite storage
3. Closing and reopening (simulating app restart)
4. Verifying data persists correctly
5. Querying time ranges and hierarchies
"""

import os
import tempfile

from soil.data import Path, Sample, SampleTree, Timestamp, Value

from soil_sqlite import SQLiteStorage


def read_samples(storage: SQLiteStorage, path: Path, start=None, end=None, limit=None):
    """The samples of a path in the order of the storage (newest first without `start`)"""
    return storage.treeSync(path, start, end, 0, limit).samples


def current_sample(storage: SQLiteStorage, path: Path):
    """The most recent sample of a path that is not in the future"""
    result = read_samples(storage, path, end=Timestamp.current(), limit=1)
    return result[0] if result else None


def demo_sensor_network() -> None:
    """
    Simulate a soil sensor network with hierarchical data.

    Sensor hierarchy:
    garden/
      row1/
        sensor_a (temperature, moisture, pH)
        sensor_b (temperature)
      row2/
        sensor_c (temperature)
    """
    print("=" * 60)
    print("SOIL SQLite Demo: Sensor Network")
    print("=" * 60)

    # Create a temporary database (in production, use a real file path)
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = os.path.join(temp_dir, "soil_demo.sqlite")

        # === PHASE 1: Store sensor data ===
        print("\n[Phase 1] Storing sensor data...")
        storage = SQLiteStorage(db_path)

        # Garden row 1, sensor A - temperature readings (3 samples)
        temp_samples_a = [
            Sample(Value(22.5), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(23.1), Timestamp.fromTimeIntervalSince1970(2000.0)),
            Sample(Value(24.0), Timestamp.fromTimeIntervalSince1970(3000.0)),
        ]
        storage.accept(
            SampleTree(temp_samples_a),
            Path(["garden", "row1", "sensor_a", "temperature"])
        )

        # Garden row 1, sensor A - moisture readings
        moisture_samples_a = [
            Sample(Value(45.2), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(44.8), Timestamp.fromTimeIntervalSince1970(2000.0)),
            Sample(Value(46.1), Timestamp.fromTimeIntervalSince1970(3000.0)),
        ]
        storage.accept(
            SampleTree(moisture_samples_a),
            Path(["garden", "row1", "sensor_a", "moisture"])
        )

        # Garden row 1, sensor B
        storage.accept(
            SampleTree([Sample(Value(21.0), Timestamp.fromTimeIntervalSince1970(1000.0))]),
            Path(["garden", "row1", "sensor_b", "temperature"])
        )

        # Garden row 2, sensor C
        storage.accept(
            SampleTree([Sample(Value(25.5), Timestamp.fromTimeIntervalSince1970(1000.0))]),
            Path(["garden", "row2", "sensor_c", "temperature"])
        )

        # Complex nested data: sensor configuration
        config_value = Value({
            "sensor_id": Value("A1B2C3"),
            "location": Value.path("garden", "row1", "sensor_a"),
            "calibration": Value([Value(0.98), Value(1.02), Value(0.99)]),
            "active": Value(1),  # Boolean not supported, use 1 for true
        })
        storage.accept(
            SampleTree.ofValue(config_value, Timestamp.fromTimeIntervalSince1970(1000.0)),
            Path(["sensors", "config", "A1B2C3"])
        )

        storage.close()
        print("  Data stored successfully!")

        # === PHASE 2: Simulate app restart (reconnect to database) ===
        print("\n[Phase 2] App restarted - reconnecting to database...")
        storage = SQLiteStorage(db_path)

        # === PHASE 3: Retrieve and verify data ===
        print("\n[Phase 3] Retrieving stored data...")

        # Retrieve temperature for sensor A
        temp_path = Path(["garden", "row1", "sensor_a", "temperature"])
        temp_samples = read_samples(storage, temp_path)
        print(f"\n  Temperature at {temp_path}:")
        for sample in temp_samples:
            print(f"    {sample.time.timeIntervalSince1970:.1f}s: {sample.value.doubleValue:.1f} C")

        # Retrieve moisture for sensor A
        moisture_path = Path(["garden", "row1", "sensor_a", "moisture"])
        moisture_samples = read_samples(storage, moisture_path)
        print(f"\n  Moisture at {moisture_path}:")
        for sample in moisture_samples:
            print(f"    {sample.time.timeIntervalSince1970:.1f}s: {sample.value.doubleValue:.1f}%")

        # Retrieve sensor B temperature (single sample)
        sensor_b_temp = current_sample(storage, Path(["garden", "row1", "sensor_b", "temperature"]))
        print(f"\n  Sensor B temperature: {sensor_b_temp.value.doubleValue:.1f} C")

        # Retrieve complex configuration
        config_sample = current_sample(storage, Path(["sensors", "config", "A1B2C3"]))
        print(f"\n  Sensor config (path: {config_sample.value.pathValue}):")
        config = config_sample.value.mapValue
        print(f"    sensor_id: {config['sensor_id'].stringValue}")
        print(f"    calibration: {[v.doubleValue for v in config['calibration'].listValue]}")

        storage.close()

        print("\n" + "=" * 60)
        print("Demo complete!")
        print("=" * 60)


def demo_time_series_queries() -> None:
    """Demonstrate time-series queries with filtering."""
    print("\n" + "=" * 60)
    print("SOIL SQLite Demo: Time-Series Queries")
    print("=" * 60)

    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = os.path.join(temp_dir, "timeseries_demo.sqlite")

        storage = SQLiteStorage(db_path)

        # Store 100 samples at 1-second intervals
        path = Path(["sensor", "readings"])
        samples = [
            Sample(Value(i * 10), Timestamp.fromTimeIntervalSince1970(float(i)))
            for i in range(100)
        ]
        storage.accept(SampleTree(samples), path)
        storage.close()

        # Reconnect and query
        storage = SQLiteStorage(db_path)

        # Get all samples
        all_samples = read_samples(storage, path)
        print(f"\n  Total samples: {len(all_samples)}")

        # Get samples in a time range (between 20s and 30s)
        start = Timestamp.fromTimeIntervalSince1970(20.0)
        end = Timestamp.fromTimeIntervalSince1970(30.0)
        range_samples = read_samples(storage, path, start=start, end=end)
        print(f"  Samples between 20s-30s: {len(range_samples)}")
        print(f"    First: {range_samples[0].value.intValue}")
        print(f"    Last: {range_samples[-1].value.intValue}")

        # Limit results
        limited = read_samples(storage, path, limit=5)
        print(f"\n  First 5 samples: {[s.value.intValue for s in limited]}")

        storage.close()

        print("\n" + "=" * 60)


def demo_tree_hierarchy() -> None:
    """Demonstrate hierarchical tree operations."""
    print("\n" + "=" * 60)
    print("SOIL SQLite Demo: Tree Hierarchy")
    print("=" * 60)

    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = os.path.join(temp_dir, "hierarchy_demo.sqlite")

        storage = SQLiteStorage(db_path)

        # Create a tree: plant/leaves/1, plant/leaves/2, plant/stem
        leaf1 = SampleTree.ofValue(Value(100))
        leaf2 = SampleTree.ofValue(Value(200))
        stem = SampleTree.ofValue(Value(300))

        branch1 = SampleTree(children={"leaf1": leaf1, "leaf2": leaf2})
        branch2 = SampleTree(children={"stem": stem})

        plant = SampleTree(children={"branch1": branch1, "branch2": branch2})

        storage.accept(plant, Path(["plant"]))
        storage.close()

        # Reconnect and retrieve with different depths
        storage = SQLiteStorage(db_path)

        print("\n  Full tree retrieval:")
        full_tree = storage.treeSync(Path(["plant"]))
        print(f"    Root children: {list(full_tree.children.keys())}")

        print("\n  With depth=1 (one level):")
        depth1 = storage.treeSync(Path(["plant"]), depth=1)
        print(f"    Root children: {list(depth1.children.keys())}")
        print(f"    branch1 children: {list(depth1.children['branch1'].children.keys())}")

        print("\n  With depth=2 (two levels):")
        depth2 = storage.treeSync(Path(["plant"]), depth=2)
        print(f"    branch1 children: {list(depth2.children['branch1'].children.keys())}")

        print("\n  Direct leaf value:")
        leaf_value = storage.treeSync(Path(["plant", "branch1", "leaf1"]))
        print(f"    leaf1 value: {leaf_value.samples[0].value.intValue}")

        storage.close()

        print("\n" + "=" * 60)


if __name__ == "__main__":
    demo_sensor_network()
    demo_time_series_queries()
    demo_tree_hierarchy()