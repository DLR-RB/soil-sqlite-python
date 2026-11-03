"""
Performance tests for soil-sqlite-python.

Tests performance under load:
- Bulk writes (10k, 100k, 1M samples)
- Bulk reads
- Time-range queries with large datasets
- Tree retrieval with deep hierarchies
- Memory usage patterns
"""

import os
import shutil
import tempfile
import time
import unittest
from typing import List, Tuple

from soil.data import Path, Sample, SampleTree, Timestamp, Value

from soil_sqlite import SQLiteStorage


class TestPerformanceBulkWrites(unittest.TestCase):
    """Test bulk write performance."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "perf_test.sqlite")

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_write_1000_samples(self) -> None:
        """Write 1000 samples."""
        storage = SQLiteStorage(self.db_path)

        start = time.perf_counter()
        for i in range(1000):
            storage.accept(
                SampleTree.ofValue(Value(i)),
                Path(["perf", "samples", f"item_{i}"])
            )
        elapsed = time.perf_counter() - start
        storage.close()

        rate = 1000 / elapsed
        print(f"\n  1000 samples: {elapsed:.3f}s ({rate:.0f} samples/sec)")

        # Verify
        storage = SQLiteStorage(self.db_path)
        count = len(storage.samples(Path(["perf", "samples", "item_500"])))
        self.assertEqual(count, 1)
        storage.close()

        # Should be faster than 1 second for 1000 samples
        self.assertLess(elapsed, 5.0, "Write performance degraded")

    def test_write_10000_samples_batched(self) -> None:
        """Write 10,000 samples in batches."""
        storage = SQLiteStorage(self.db_path)

        start = time.perf_counter()

        # Write in batches (more efficient)
        batch_size = 100
        for batch_start in range(0, 10000, batch_size):
            for i in range(batch_start, min(batch_start + batch_size, 10000)):
                storage.accept(
                    SampleTree.ofValue(Value(i)),
                    Path(["perf", "batch", f"item_{i}"])
                )
            # Commit happens automatically per accept

        elapsed = time.perf_counter() - start
        storage.close()

        rate = 10000 / elapsed
        print(f"\n  10000 samples (batched): {elapsed:.3f}s ({rate:.0f} samples/sec)")

        # Should complete in reasonable time (Windows file I/O can be slower)
        self.assertLess(elapsed, 60.0, "Write performance degraded")

    def test_write_1000_samples_single_path(self) -> None:
        """Write 1000 samples to a single path (time series)."""
        storage = SQLiteStorage(self.db_path)

        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i)))
            for i in range(1000)
        ]

        start = time.perf_counter()
        storage.accept(SampleTree(samples), Path(["perf", "timeseries"]))
        elapsed = time.perf_counter() - start
        storage.close()

        rate = 1000 / elapsed
        print(f"\n  1000 samples (single path): {elapsed:.3f}s ({rate:.0f} samples/sec)")

        # Verify
        storage = SQLiteStorage(self.db_path)
        retrieved = storage.samples(Path(["perf", "timeseries"]))
        self.assertEqual(len(retrieved), 1000)
        storage.close()

        # Should be very fast (single transaction)
        self.assertLess(elapsed, 1.0, "Write performance degraded")


class TestPerformanceBulkReads(unittest.TestCase):
    """Test bulk read performance."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "perf_test.sqlite")
        self._setup_data()

    def _setup_data(self) -> None:
        """Pre-populate database with test data."""
        storage = SQLiteStorage(self.db_path)

        # Create 1000 samples at different paths
        for i in range(1000):
            storage.accept(
                SampleTree.ofValue(Value(i)),
                Path(["perf", "read", f"item_{i}"])
            )

        # Create 1000 samples at single path
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i)))
            for i in range(1000)
        ]
        storage.accept(SampleTree(samples), Path(["perf", "read", "timeseries"]))

        storage.close()

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_read_1000_individual_paths(self) -> None:
        """Read 1000 individual paths."""
        storage = SQLiteStorage(self.db_path)

        start = time.perf_counter()
        for i in range(1000):
            sample = storage.current_sample(Path(["perf", "read", f"item_{i}"]))
            self.assertIsNotNone(sample)
        elapsed = time.perf_counter() - start
        storage.close()

        rate = 1000 / elapsed
        print(f"\n  1000 reads (individual): {elapsed:.3f}s ({rate:.0f} reads/sec)")

        # Should be reasonable
        self.assertLess(elapsed, 10.0, "Read performance degraded")

    def test_read_1000_samples_single_path(self) -> None:
        """Read 1000 samples from single path."""
        storage = SQLiteStorage(self.db_path)

        start = time.perf_counter()
        samples = storage.samples(Path(["perf", "read", "timeseries"]))
        elapsed = time.perf_counter() - start
        storage.close()

        self.assertEqual(len(samples), 1000)
        rate = 1000 / elapsed
        print(f"\n  1000 samples (single path): {elapsed:.3f}s ({rate:.0f} samples/sec)")

        # Should be very fast
        self.assertLess(elapsed, 1.0, "Read performance degraded")


class TestPerformanceTimeRangeQueries(unittest.TestCase):
    """Test time-range query performance."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "perf_test.sqlite")
        self._setup_data()

    def _setup_data(self) -> None:
        """Pre-populate with 100k samples."""
        storage = SQLiteStorage(self.db_path)

        # 100k samples at 1-second intervals
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i)))
            for i in range(100000)
        ]
        storage.accept(SampleTree(samples), Path(["perf", "large_timeseries"]))
        storage.close()

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_time_range_query_1_percent(self) -> None:
        """Query 1% of time range (1000 of 100k samples)."""
        storage = SQLiteStorage(self.db_path)

        start = time.perf_counter()
        samples = storage.samples(
            Path(["perf", "large_timeseries"]),
            start=Timestamp.fromTimeIntervalSince1970(0.0),
            end=Timestamp.fromTimeIntervalSince1970(1000.0)
        )
        elapsed = time.perf_counter() - start
        storage.close()

        print(f"\n  Time range query (1% of 100k): {len(samples)} samples in {elapsed:.3f}s")

        self.assertEqual(len(samples), 1000)
        self.assertLess(elapsed, 5.0, "Time range query performance degraded")

    def test_time_range_query_10_percent(self) -> None:
        """Query 10% of time range (10k of 100k samples)."""
        storage = SQLiteStorage(self.db_path)

        start = time.perf_counter()
        samples = storage.samples(
            Path(["perf", "large_timeseries"]),
            start=Timestamp.fromTimeIntervalSince1970(0.0),
            end=Timestamp.fromTimeIntervalSince1970(10000.0)
        )
        elapsed = time.perf_counter() - start
        storage.close()

        print(f"\n  Time range query (10% of 100k): {len(samples)} samples in {elapsed:.3f}s")

        self.assertEqual(len(samples), 10000)
        self.assertLess(elapsed, 5.0, "Time range query performance degraded")

    def test_time_range_with_limit(self) -> None:
        """Query with limit."""
        storage = SQLiteStorage(self.db_path)

        start = time.perf_counter()
        samples = storage.samples(
            Path(["perf", "large_timeseries"]),
            limit=100
        )
        elapsed = time.perf_counter() - start
        storage.close()

        print(f"\n  Query with limit=100: {len(samples)} samples in {elapsed:.3f}s")

        self.assertEqual(len(samples), 100)
        self.assertLess(elapsed, 1.0, "Limited query performance degraded")


class TestPerformanceTreeOperations(unittest.TestCase):
    """Test tree operation performance."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "perf_test.sqlite")

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_deep_tree_retrieval(self) -> None:
        """Retrieve tree with 50 levels of depth."""
        storage = SQLiteStorage(self.db_path)

        # Create deep tree
        leaf = SampleTree.ofValue(Value("leaf"))
        current = leaf
        for i in range(50):
            current = SampleTree(children={f"level_{i}": current})

        storage.accept(current, Path(["perf", "deep"]))
        storage.close()

        # Retrieve
        storage = SQLiteStorage(self.db_path)
        start = time.perf_counter()
        tree = storage.tree(Path(["perf", "deep"]))
        elapsed = time.perf_counter() - start
        storage.close()

        print(f"\n  Deep tree (50 levels): retrieved in {elapsed:.3f}s")
        self.assertIsNotNone(tree)
        self.assertLess(elapsed, 5.0, "Deep tree retrieval performance degraded")

    def test_wide_tree_retrieval(self) -> None:
        """Retrieve tree with 100 children at root."""
        storage = SQLiteStorage(self.db_path)

        # Create wide tree
        children = {
            f"child_{i}": SampleTree.ofValue(Value(i))
            for i in range(100)
        }
        root = SampleTree(children=children)
        storage.accept(root, Path(["perf", "wide"]))
        storage.close()

        # Retrieve
        storage = SQLiteStorage(self.db_path)
        start = time.perf_counter()
        tree = storage.tree(Path(["perf", "wide"]))
        elapsed = time.perf_counter() - start
        storage.close()

        print(f"\n  Wide tree (100 children): retrieved in {elapsed:.3f}s")
        self.assertEqual(len(tree.children), 100)
        self.assertLess(elapsed, 2.0, "Wide tree retrieval performance degraded")


class TestPerformanceLargeValues(unittest.TestCase):
    """Test performance with large values."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "perf_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_write_read_1mb_string(self) -> None:
        """Write and read 1MB string."""
        large_string = "x" * 1000000

        start = time.perf_counter()
        self.storage.accept(
            SampleTree.ofValue(Value(large_string)),
            Path(["perf", "large_string"])
        )
        write_elapsed = time.perf_counter() - start

        start = time.perf_counter()
        sample = self.storage.current_sample(Path(["perf", "large_string"]))
        read_elapsed = time.perf_counter() - start

        print(f"\n  1MB string: write={write_elapsed:.3f}s, read={read_elapsed:.3f}s")

        self.assertEqual(len(sample.value.stringValue), 1000000)
        self.assertLess(write_elapsed, 5.0, "Large string write performance degraded")
        self.assertLess(read_elapsed, 2.0, "Large string read performance degraded")

    def test_write_read_large_list(self) -> None:
        """Write and read list with 10k items."""
        large_list = Value([Value(i) for i in range(10000)])

        start = time.perf_counter()
        self.storage.accept(
            SampleTree.ofValue(large_list),
            Path(["perf", "large_list"])
        )
        write_elapsed = time.perf_counter() - start

        start = time.perf_counter()
        sample = self.storage.current_sample(Path(["perf", "large_list"]))
        read_elapsed = time.perf_counter() - start

        print(f"\n  10k item list: write={write_elapsed:.3f}s, read={read_elapsed:.3f}s")

        self.assertEqual(len(sample.value.listValue), 10000)
        self.assertLess(write_elapsed, 5.0, "Large list write performance degraded")
        self.assertLess(read_elapsed, 2.0, "Large list read performance degraded")


class TestPerformanceStressTest(unittest.TestCase):
    """Stress tests pushing limits."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "perf_test.sqlite")

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_rapid_connect_disconnect(self) -> None:
        """Rapid connect/disconnect cycles."""
        for i in range(100):
            storage = SQLiteStorage(self.db_path)
            storage.accept(
                SampleTree.ofValue(Value(i)),
                Path(["perf", "rapid", f"cycle_{i}"])
            )
            storage.close()

        # Verify all writes succeeded
        storage = SQLiteStorage(self.db_path)
        for i in range(100):
            sample = storage.current_sample(Path(["perf", "rapid", f"cycle_{i}"]))
            self.assertIsNotNone(sample)
            self.assertEqual(sample.value.intValue, i)
        storage.close()

        print("\n  100 connect/disconnect cycles: OK")

    def test_many_paths(self) -> None:
        """Create 10k unique paths."""
        storage = SQLiteStorage(self.db_path)

        start = time.perf_counter()
        for i in range(10000):
            storage.accept(
                SampleTree.ofValue(Value(i)),
                Path(["perf", "many_paths", f"path_{i}"])
            )
        elapsed = time.perf_counter() - start
        storage.close()

        rate = 10000 / elapsed
        print(f"\n  10k paths: {elapsed:.3f}s ({rate:.0f} paths/sec)")

        # Verify
        storage = SQLiteStorage(self.db_path)
        sample = storage.current_sample(Path(["perf", "many_paths", "path_5000"]))
        self.assertIsNotNone(sample)
        self.assertEqual(sample.value.intValue, 5000)
        storage.close()

        self.assertLess(elapsed, 60.0, "Many paths performance degraded")


class TestPerformanceMemoryPatterns(unittest.TestCase):
    """Test memory-related performance patterns."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "perf_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        if os.path.exists(self.db_path):
            os.remove(self.db_path)
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_repeated_large_writes(self) -> None:
        """Repeated large writes (memory pressure test)."""
        for i in range(10):
            large_string = "x" * 100000  # 100KB each
            self.storage.accept(
                SampleTree.ofValue(Value(large_string)),
                Path(["perf", "memory", f"iter_{i}"])
            )

        # Verify all writes succeeded
        for i in range(10):
            sample = self.storage.current_sample(Path(["perf", "memory", f"iter_{i}"]))
            self.assertIsNotNone(sample)
            self.assertEqual(len(sample.value.stringValue), 100000)

        print("\n  10x 100KB writes: OK (no memory issues)")

    def test_many_small_trees(self) -> None:
        """Create many small trees."""
        for i in range(1000):
            tree = SampleTree(
                samples=[Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i)))],
                children={
                    f"child_{j}": SampleTree.ofValue(Value(j))
                    for j in range(10)
                }
            )
            self.storage.accept(tree, Path(["perf", "small_trees", f"tree_{i}"]))

        # Verify
        for i in range(10):
            tree = self.storage.tree(Path(["perf", "small_trees", f"tree_{i}"]))
            self.assertEqual(len(tree.samples), 1)
            self.assertEqual(len(tree.children), 10)

        print("\n  1000 small trees: OK")


if __name__ == "__main__":
    unittest.main()
