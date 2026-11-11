"""
Integration demo for soil-sqlite-python.

Demonstrates and tests:
1. Creating SOIL trees with various value types
2. Storing them via SQLite storage
3. Verifying data persists correctly
4. Reconnecting and retrieving stored data
5. Tree hierarchy operations
6. Time-series queries
"""

import asyncio
import os
import tempfile
import unittest

from soil.data import Path, Sample, SampleTree, Timestamp, Value, ValueType

from soil_sqlite import SQLiteStorage


class TestDemoIntegration(unittest.IsolatedAsyncioTestCase):
    """
    End-to-end demo of soil-core-python with SQLite storage.

    This test demonstrates a realistic workflow:
    1. Create a soil sensor network with hierarchical data
    2. Store samples with timestamps
    3. Close connection (simulating app restart)
    4. Reconnect and verify all data is intact
    5. Query time ranges and hierarchies
    """

    async def asyncSetUp(self) -> None:
        """Create a temporary database for testing."""
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "soil_demo.sqlite")

    async def asyncTearDown(self) -> None:
        """Clean up temporary files."""
        import shutil
        try:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        except Exception:
            pass

    async def test_full_workflow_sensor_network(self) -> None:
        """
        Simulate a soil sensor network:
        - Multiple sensors in a hierarchy (garden/row/sensor)
        - Temperature, moisture, pH readings with timestamps
        - Verify data persists after reconnect
        """
        print("\n=== Testing Full Workflow: Sensor Network ===")

        # === PHASE 1: First session - Create and store data ===
        print("Phase 1: Storing sensor data...")

        storage1 = SQLiteStorage(self.db_path)

        # Define sensor hierarchy:
        # garden/
        #   row1/
        #     sensor_a (temperature, moisture, pH)
        #     sensor_b (temperature, moisture, pH)
        #   row2/
        #     sensor_c (temperature, moisture, pH)

        # Garden row 1, sensor A - temperature readings
        temp_samples_a = [
            Sample(Value(22.5), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(23.1), Timestamp.fromTimeIntervalSince1970(2000.0)),
            Sample(Value(24.0), Timestamp.fromTimeIntervalSince1970(3000.0)),
        ]
        temp_tree_a = SampleTree(temp_samples_a)
        request = storage1.accept(temp_tree_a, Path(["garden", "row1", "sensor_a", "temperature"]))
        await request.wait()

        # Garden row 1, sensor A - moisture readings
        moisture_samples_a = [
            Sample(Value(45.2), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(44.8), Timestamp.fromTimeIntervalSince1970(2000.0)),
            Sample(Value(46.1), Timestamp.fromTimeIntervalSince1970(3000.0)),
        ]
        moisture_tree_a = SampleTree(moisture_samples_a)
        request = storage1.accept(
            moisture_tree_a,
            Path(["garden", "row1", "sensor_a", "moisture"])
        )
        await request.wait()

        # Garden row 1, sensor A - pH readings
        ph_samples_a = [
            Sample(Value(6.5), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(6.4), Timestamp.fromTimeIntervalSince1970(2000.0)),
            Sample(Value(6.6), Timestamp.fromTimeIntervalSince1970(3000.0)),
        ]
        ph_tree_a = SampleTree(ph_samples_a)
        request = storage1.accept(ph_tree_a, Path(["garden", "row1", "sensor_a", "ph"]))
        await request.wait()

        # Garden row 1, sensor B
        request = storage1.accept(
            SampleTree([Sample(Value(21.0), Timestamp.fromTimeIntervalSince1970(1000.0))]),
            Path(["garden", "row1", "sensor_b", "temperature"])
        )
        await request.wait()

        # Garden row 2, sensor C
        request = storage1.accept(
            SampleTree([Sample(Value(25.5), Timestamp.fromTimeIntervalSince1970(1000.0))]),
            Path(["garden", "row2", "sensor_c", "temperature"])
        )
        await request.wait()

        # Complex nested data: sensor configuration
        # Note: SOIL Value doesn't support boolean, use integer 1 for true
        config_value = Value({
            "sensor_id": Value("A1B2C3"),
            "location": Value.path("garden", "row1", "sensor_a"),
            "calibration": Value([0.98, 1.02, 0.99]),
            "active": Value(1),  # Boolean not supported, use 1 for true
        })
        request = storage1.accept(
            SampleTree.ofValue(config_value, Timestamp.fromTimeIntervalSince1970(1000.0)),
            Path(["sensors", "config", "A1B2C3"])
        )
        await request.wait()

        storage1.close()
        print("  Data stored successfully")

        # === PHASE 2: Close connection (simulating app restart) ===
        print("Phase 2: Connection closed (app restarted)...")

        # === PHASE 3: Reconnect and verify data ===
        print("Phase 3: Reconnecting and verifying data...")

        storage2 = SQLiteStorage(self.db_path)

        # Verify temperature readings for sensor A
        temp_samples = await storage2.samples(Path(["garden", "row1", "sensor_a", "temperature"]))
        self.assertEqual(len(temp_samples), 3)
        self.assertEqual(temp_samples[0].value.doubleValue, 22.5)
        self.assertEqual(temp_samples[1].value.doubleValue, 23.1)
        self.assertEqual(temp_samples[2].value.doubleValue, 24.0)
        print("  Temperature readings: OK")

        # Verify moisture readings
        moisture_samples = await storage2.samples(Path(["garden", "row1", "sensor_a", "moisture"]))
        self.assertEqual(len(moisture_samples), 3)
        self.assertEqual(moisture_samples[0].value.doubleValue, 45.2)
        print("  Moisture readings: OK")

        # Verify pH readings
        ph_samples = await storage2.samples(Path(["garden", "row1", "sensor_a", "ph"]))
        self.assertEqual(len(ph_samples), 3)
        self.assertEqual(ph_samples[0].value.doubleValue, 6.5)
        print("  pH readings: OK")

        # Verify sensor B
        sensor_b_temp = await storage2.currentSample(Path(["garden", "row1", "sensor_b", "temperature"]))
        self.assertIsNotNone(sensor_b_temp)
        assert sensor_b_temp is not None
        self.assertEqual(sensor_b_temp.value.doubleValue, 21.0)
        print("  Sensor B temperature: OK")

        # Verify sensor C
        sensor_c_temp = await storage2.currentSample(Path(["garden", "row2", "sensor_c", "temperature"]))
        self.assertIsNotNone(sensor_c_temp)
        assert sensor_c_temp is not None
        self.assertEqual(sensor_c_temp.value.doubleValue, 25.5)
        print("  Sensor C temperature: OK")

        # Verify complex nested configuration
        config_sample = await storage2.currentSample(Path(["sensors", "config", "A1B2C3"]))
        self.assertIsNotNone(config_sample)
        assert config_sample is not None
        self.assertEqual(config_sample.value.type, ValueType.MAP)
        config = config_sample.value.mapValue
        self.assertIsNotNone(config)
        self.assertEqual(config["sensor_id"].stringValue, "A1B2C3")
        self.assertEqual(config["active"].intValue, 1)  # Boolean uses integer
        print("  Complex configuration: OK")

        storage2.close()
        print("Phase 3: All data verified successfully!")

    async def test_tree_hierarchy_operations(self) -> None:
        """
        Test SOIL tree hierarchy operations:
        - Storing nested trees
        - Retrieving subtrees with depth limits
        - Time range filtering
        """
        print("\n=== Testing Tree Hierarchy Operations ===")

        storage = SQLiteStorage(self.db_path)

        # Create a hierarchy: plant/leaves/1, plant/leaves/2, plant/stem
        leaf1 = SampleTree.ofValue(Value(100))
        leaf2 = SampleTree.ofValue(Value(200))
        stem = SampleTree.ofValue(Value(300))

        branch1 = SampleTree(children={"leaf1": leaf1, "leaf2": leaf2})
        branch2 = SampleTree(children={"stem": stem})

        plant = SampleTree(children={"branch1": branch1, "branch2": branch2})

        request = storage.accept(plant, Path(["plant"]))
        await request.wait()

        # Retrieve full tree (depth=None)
        full_tree = await storage.tree(Path(["plant"]))
        self.assertIn("branch1", full_tree.children)
        self.assertIn("branch2", full_tree.children)
        print("  Full tree retrieval: OK")

        # Retrieve with depth=0 (only samples at root, none in this case)
        shallow_tree = await storage.tree(Path(["plant"]), depth=0)
        self.assertEqual(len(shallow_tree.samples), 0)
        self.assertEqual(len(shallow_tree.children), 0)
        print("  Depth=0 (samples only): OK")

        # Retrieve with depth=1 (root + immediate children)
        depth1_tree = await storage.tree(Path(["plant"]), depth=1)
        self.assertIn("branch1", depth1_tree.children)
        self.assertIn("branch2", depth1_tree.children)
        # Children at depth 1 should not have their own children
        self.assertEqual(len(depth1_tree.children["branch1"].children), 0)
        print("  Depth=1 (one level): OK")

        # Retrieve with depth=2 (root + two levels)
        depth2_tree = await storage.tree(Path(["plant"]), depth=2)
        self.assertIn("leaf1", depth2_tree.children["branch1"].children)
        self.assertIn("leaf2", depth2_tree.children["branch1"].children)
        print("  Depth=2 (two levels): OK")

        # Verify values at leaf nodes
        leaf1_tree = await storage.tree(Path(["plant", "branch1", "leaf1"]))
        self.assertEqual(leaf1_tree.samples[0].value.intValue, 100)
        print("  Leaf node value verification: OK")

        storage.close()

    async def test_time_series_queries(self) -> None:
        """
        Test time-series operations:
        - Multiple samples per path
        - Time range filtering
        - Limit results
        - Upsert behavior (same timestamp overwrites)
        """
        print("\n=== Testing Time-Series Queries ===")

        storage = SQLiteStorage(self.db_path)

        path = Path(["metrics", "cpu_usage"])

        # Store 10 samples at different timestamps
        samples = []
        for i in range(10):
            samples.append(Sample(Value(i * 10), Timestamp.fromTimeIntervalSince1970(float(i * 100))))

        request = storage.accept(SampleTree(samples), path)
        await request.wait()

        # Get all samples
        all_samples = await storage.samples(path)
        self.assertEqual(len(all_samples), 10)
        self.assertEqual(all_samples[0].value.intValue, 0)
        self.assertEqual(all_samples[9].value.intValue, 90)
        print("  All samples retrieved: OK")

        # Time range: get samples between 200 and 700 (exclusive start, inclusive end)
        start = Timestamp.fromTimeIntervalSince1970(200.0)
        end = Timestamp.fromTimeIntervalSince1970(700.0)
        range_samples = await storage.samples(path, start=start, end=end)
        self.assertEqual(len(range_samples), 5)  # samples 3,4,5,6,7 (values 30,40,50,60,70)
        self.assertEqual(range_samples[0].value.intValue, 30)
        print("  Time range query: OK")

        # Limit results
        limited_samples = await storage.samples(path, limit=3)
        self.assertEqual(len(limited_samples), 3)
        self.assertEqual(limited_samples[0].value.intValue, 0)
        print("  Limit results: OK")

        # Upsert test: same timestamp should overwrite
        dup_ts = Timestamp.fromTimeIntervalSince1970(500.0)
        upsert_tree = SampleTree.ofValue(Value(999), timestamp=dup_ts)
        request = storage.accept(upsert_tree, path)
        await request.wait()

        # Should still have 10 samples, but value at index 5 should be 999
        all_samples = await storage.samples(path)
        self.assertEqual(len(all_samples), 10)
        self.assertEqual(all_samples[5].value.intValue, 999)  # Was 50, now 999
        print("  Upsert (overwrite): OK")

        storage.close()

    async def test_all_value_types(self) -> None:
        """
        Test all SOIL value types are stored and retrieved correctly:
        - null
        - integer
        - double
        - string
        - data (bytes)
        - path
        - list
        - map
        """
        print("\n=== Testing All Value Types ===")

        storage = SQLiteStorage(self.db_path)

        test_cases = [
            ("null", Value(None), "isNull", True),
            ("integer", Value(42), "intValue", 42),
            ("double", Value(3.14), "doubleValue", 3.14),
            ("string", Value("hello world"), "stringValue", "hello world"),
            ("data", Value(b"\x00\x01\x02"), "dataValue", b"\x00\x01\x02"),
            ("path", Value.path("a", "b", "c"), "pathValue", Path(["a", "b", "c"])),
            ("list", Value([Value(1), Value(2)]), "listValue", None),  # Special check
            ("map", Value({"key": Value("value")}), "mapValue", None),  # Special check
        ]

        for name, value, check_attr, expected in test_cases:
            request = storage.accept(SampleTree.ofValue(value), Path(["types", name]))
            await request.wait()
            retrieved = await storage.currentSample(Path(["types", name]))
            self.assertIsNotNone(retrieved, f"No sample for {name}")
            assert retrieved is not None

            if name == "list":
                self.assertEqual(retrieved.value.type, ValueType.LIST)
                items = retrieved.value.listValue
                self.assertIsNotNone(items)
                self.assertEqual(len(items), 2)
                self.assertEqual(items[0].intValue, 1)
            elif name == "map":
                self.assertEqual(retrieved.value.type, ValueType.MAP)
                entries = retrieved.value.mapValue
                self.assertIsNotNone(entries)
                self.assertEqual(entries["key"].stringValue, "value")
            else:
                actual = getattr(retrieved.value, check_attr)
                self.assertEqual(actual, expected, f"Value mismatch for {name}")

            print(f"  {name}: OK")

        storage.close()

    async def test_concurrent_writes_and_reads(self) -> None:
        """
        Test that the internal actor pattern works correctly
        by simulating concurrent access patterns.
        """
        print("\n=== Testing Concurrent Access ===")

        import threading
        import time

        storage = SQLiteStorage(self.db_path)

        errors = []
        results = []

        def write_worker(thread_id: int) -> None:
            async def do_write() -> None:
                try:
                    path = Path([f"thread_{thread_id}"])
                    for i in range(5):
                        request = storage.accept(
                            SampleTree.ofValue(Value(thread_id * 100 + i)),
                            path
                        )
                        await request.wait()
                        time.sleep(0.001)  # Small delay to increase interleaving
                except Exception as e:
                    errors.append((thread_id, "write", e))

            asyncio.run(do_write())

        def read_worker(thread_id: int) -> None:
            async def do_read() -> None:
                try:
                    path = Path([f"thread_{thread_id}"])
                    for _ in range(5):
                        samples = await storage.samples(path)
                        results.append((thread_id, len(samples)))
                        time.sleep(0.001)
                except Exception as e:
                    errors.append((thread_id, "read", e))

            asyncio.run(do_read())

        # Start multiple writers and readers
        threads = []
        for i in range(3):
            threads.append(threading.Thread(target=write_worker, args=(i,)))
            threads.append(threading.Thread(target=read_worker, args=(i,)))

        for t in threads:
            t.start()

        for t in threads:
            t.join()

        # No errors should occur
        self.assertEqual(len(errors), 0, f"Errors during concurrent access: {errors}")
        print("  Concurrent access: OK (no errors)")

        storage.close()

    async def test_delete_operations(self) -> None:
        """
        Test delete operations:
        - Delete all samples at a path
        - Delete within time range
        """
        print("\n=== Testing Delete Operations ===")

        storage = SQLiteStorage(self.db_path)

        path = Path(["data", "to_delete"])

        # Store 10 samples
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i * 100)))
            for i in range(10)
        ]
        request = storage.accept(SampleTree(samples), path)
        await request.wait()

        # Verify all 10 exist
        self.assertEqual(len(await storage.samples(path)), 10)
        print("  Pre-delete count: 10")

        # Delete all
        delete_request = storage.delete(path)
        await delete_request.wait()
        self.assertEqual(len(await storage.samples(path)), 0)
        print("  Delete all: OK")

        # Store new samples for time-range delete test
        # Using timestamps in milliseconds directly for clearer math
        new_samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i) / 1000.0))  # i ms
            for i in range(20)
        ]
        request = storage.accept(SampleTree(new_samples), path)
        await request.wait()

        # Delete samples 5-10ms (exclusive start, inclusive end)
        # This deletes samples at ts > 5 AND ts <= 10, i.e., 6,7,8,9,10 (values 6-10)
        start = Timestamp.fromTimeIntervalSince1970(5.0 / 1000.0)  # 5ms
        end = Timestamp.fromTimeIntervalSince1970(10.0 / 1000.0)   # 10ms
        delete_request = storage.delete(path, start=start, end=end)
        await delete_request.wait()

        # Should have 15 remaining (0,1,2,3,4,5 and 11,12,...19)
        remaining = await storage.samples(path)
        self.assertEqual(len(remaining), 15)
        self.assertEqual(remaining[0].value.intValue, 0)
        self.assertEqual(remaining[5].value.intValue, 5)  # First segment ends at value 5
        self.assertEqual(remaining[6].value.intValue, 11)  # Jump after deleted (was 10)
        self.assertEqual(remaining[14].value.intValue, 19)
        print("  Delete time range: OK")

        storage.close()


if __name__ == "__main__":
    unittest.main()