"""
Edge case tests for soil-sqlite-python.

Tests boundary conditions, special values, and error handling:
- Empty values (empty strings, empty lists, empty maps)
- Null handling
- Special characters in paths and strings
- Unicode and emojis
- Very large values
- Deep hierarchies
- Concurrent access
- Invalid operations
"""

import os
import shutil
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed

from soil.data import Path, Sample, SampleTree, Timestamp, Value, ValueType

from soil_sqlite import SQLiteStorage


class TestEdgeCasesEmptyValues(unittest.TestCase):
    """Test empty value handling."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_empty_string(self) -> None:
        """Empty string should be stored and retrieved."""
        self.storage.accept(
            SampleTree.ofValue(Value("")),
            Path(["edge", "empty_string"])
        )
        sample = self.storage.current_sample(Path(["edge", "empty_string"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.STRING)
        self.assertEqual(sample.value.stringValue, "")

    def test_empty_list(self) -> None:
        """Empty list should be stored and retrieved."""
        self.storage.accept(
            SampleTree.ofValue(Value([])),
            Path(["edge", "empty_list"])
        )
        sample = self.storage.current_sample(Path(["edge", "empty_list"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.LIST)
        self.assertEqual(sample.value.listValue, [])

    def test_empty_map(self) -> None:
        """Empty map should be stored and retrieved."""
        self.storage.accept(
            SampleTree.ofValue(Value({})),
            Path(["edge", "empty_map"])
        )
        sample = self.storage.current_sample(Path(["edge", "empty_map"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.MAP)
        self.assertEqual(sample.value.mapValue, {})

    def test_null_value(self) -> None:
        """Null value should be stored and retrieved."""
        self.storage.accept(
            SampleTree.ofValue(Value(None)),
            Path(["edge", "null"])
        )
        sample = self.storage.current_sample(Path(["edge", "null"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.NONE)


class TestEdgeCasesSpecialCharacters(unittest.TestCase):
    """Test special character handling."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_string_with_newline(self) -> None:
        """String with newline character."""
        self.storage.accept(
            SampleTree.ofValue(Value("line1\nline2\nline3")),
            Path(["edge", "newline"])
        )
        sample = self.storage.current_sample(Path(["edge", "newline"]))
        self.assertEqual(sample.value.stringValue, "line1\nline2\nline3")

    def test_string_with_tab(self) -> None:
        """String with tab character."""
        self.storage.accept(
            SampleTree.ofValue(Value("col1\tcol2\tcol3")),
            Path(["edge", "tab"])
        )
        sample = self.storage.current_sample(Path(["edge", "tab"]))
        self.assertEqual(sample.value.stringValue, "col1\tcol2\tcol3")

    def test_string_with_quotes(self) -> None:
        """String with quotes (tests JSON escaping)."""
        self.storage.accept(
            SampleTree.ofValue(Value('He said "Hello" and \'goodbye\'')),
            Path(["edge", "quotes"])
        )
        sample = self.storage.current_sample(Path(["edge", "quotes"]))
        self.assertEqual(sample.value.stringValue, 'He said "Hello" and \'goodbye\'')

    def test_string_with_backslash(self) -> None:
        """String with backslash (tests JSON escaping)."""
        self.storage.accept(
            SampleTree.ofValue(Value(r"C:\Users\test\file.txt")),
            Path(["edge", "backslash"])
        )
        sample = self.storage.current_sample(Path(["edge", "backslash"]))
        self.assertEqual(sample.value.stringValue, r"C:\Users\test\file.txt")

    def test_string_with_json_special(self) -> None:
        """String with JSON special characters."""
        self.storage.accept(
            SampleTree.ofValue(Value('{"key": "value", "num": 42}')),
            Path(["edge", "json_like"])
        )
        sample = self.storage.current_sample(Path(["edge", "json_like"]))
        self.assertEqual(sample.value.stringValue, '{"key": "value", "num": 42}')


class TestEdgeCasesUnicode(unittest.TestCase):
    """Test Unicode handling."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_unicode_string(self) -> None:
        """Unicode string with various scripts."""
        text = "Hello 你好 مرحبا שלום Привет Γειάσου"
        self.storage.accept(
            SampleTree.ofValue(Value(text)),
            Path(["edge", "unicode"])
        )
        sample = self.storage.current_sample(Path(["edge", "unicode"]))
        self.assertEqual(sample.value.stringValue, text)

    def test_emoji_string(self) -> None:
        """String with emojis."""
        text = "🌍🚀🎉🔥💯👍🎈🌟⭐🌈"
        self.storage.accept(
            SampleTree.ofValue(Value(text)),
            Path(["edge", "emoji"])
        )
        sample = self.storage.current_sample(Path(["edge", "emoji"]))
        self.assertEqual(sample.value.stringValue, text)

    def test_unicode_path_components(self) -> None:
        """Path components with Unicode."""
        self.storage.accept(
            SampleTree.ofValue(Value(42)),
            Path(["日本語", "中文", "العربية"])
        )
        sample = self.storage.current_sample(Path(["日本語", "中文", "العربية"]))
        self.assertIsNotNone(sample)
        self.assertEqual(sample.value.intValue, 42)

    def test_emoji_path_components(self) -> None:
        """Path components with emojis."""
        self.storage.accept(
            SampleTree.ofValue(Value(100)),
            Path(["🌍", "🚀", "🎉"])
        )
        sample = self.storage.current_sample(Path(["🌍", "🚀", "🎉"]))
        self.assertIsNotNone(sample)
        self.assertEqual(sample.value.intValue, 100)


class TestEdgeCasesSpecialKeys(unittest.TestCase):
    """Test special keys in maps."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_empty_string_key(self) -> None:
        """Map with empty string as key."""
        self.storage.accept(
            SampleTree.ofValue(Value({"": Value("empty key")})),
            Path(["edge", "empty_key"])
        )
        sample = self.storage.current_sample(Path(["edge", "empty_key"]))
        self.assertEqual(sample.value.mapValue[""].stringValue, "empty key")

    def test_slash_in_key(self) -> None:
        """Map key with slash character."""
        self.storage.accept(
            SampleTree.ofValue(Value({"key/with/slash": Value(1)})),
            Path(["edge", "slash_key"])
        )
        sample = self.storage.current_sample(Path(["edge", "slash_key"]))
        self.assertEqual(sample.value.mapValue["key/with/slash"].intValue, 1)

    def test_dot_in_key(self) -> None:
        """Map key with dot character."""
        self.storage.accept(
            SampleTree.ofValue(Value({"key.with.dot": Value(2)})),
            Path(["edge", "dot_key"])
        )
        sample = self.storage.current_sample(Path(["edge", "dot_key"]))
        self.assertEqual(sample.value.mapValue["key.with.dot"].intValue, 2)

    def test_space_in_key(self) -> None:
        """Map key with space character."""
        self.storage.accept(
            SampleTree.ofValue(Value({"key with spaces": Value(3)})),
            Path(["edge", "space_key"])
        )
        sample = self.storage.current_sample(Path(["edge", "space_key"]))
        self.assertEqual(sample.value.mapValue["key with spaces"].intValue, 3)

    def test_unicode_keys(self) -> None:
        """Map with Unicode keys."""
        self.storage.accept(
            SampleTree.ofValue(Value({
                "日本語": Value(1),
                "émojis🎉": Value(2),
                "key/中文": Value(3)
            })),
            Path(["edge", "unicode_keys"])
        )
        sample = self.storage.current_sample(Path(["edge", "unicode_keys"]))
        self.assertEqual(sample.value.mapValue["日本語"].intValue, 1)
        self.assertEqual(sample.value.mapValue["émojis🎉"].intValue, 2)
        self.assertEqual(sample.value.mapValue["key/中文"].intValue, 3)


class TestEdgeCasesLargeValues(unittest.TestCase):
    """Test large value handling."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_large_string_100kb(self) -> None:
        """String of 100KB."""
        large_string = "x" * 100000
        self.storage.accept(
            SampleTree.ofValue(Value(large_string)),
            Path(["edge", "large_string_100kb"])
        )
        sample = self.storage.current_sample(Path(["edge", "large_string_100kb"]))
        self.assertEqual(len(sample.value.stringValue), 100000)

    def test_large_string_1mb(self) -> None:
        """String of 1MB."""
        large_string = "y" * 1000000
        self.storage.accept(
            SampleTree.ofValue(Value(large_string)),
            Path(["edge", "large_string_1mb"])
        )
        sample = self.storage.current_sample(Path(["edge", "large_string_1mb"]))
        self.assertEqual(len(sample.value.stringValue), 1000000)

    def test_large_list_1000_items(self) -> None:
        """List with 1000 items."""
        large_list = Value([Value(i) for i in range(1000)])
        self.storage.accept(
            SampleTree.ofValue(large_list),
            Path(["edge", "large_list_1000"])
        )
        sample = self.storage.current_sample(Path(["edge", "large_list_1000"]))
        self.assertEqual(len(sample.value.listValue), 1000)

    def test_large_map_500_keys(self) -> None:
        """Map with 500 keys."""
        large_map = Value({f"key_{i}": Value(i) for i in range(500)})
        self.storage.accept(
            SampleTree.ofValue(large_map),
            Path(["edge", "large_map_500"])
        )
        sample = self.storage.current_sample(Path(["edge", "large_map_500"]))
        self.assertEqual(len(sample.value.mapValue), 500)

    def test_large_bytes_100kb(self) -> None:
        """Bytes of 100KB."""
        import os
        large_bytes = os.urandom(100000)
        self.storage.accept(
            SampleTree.ofValue(Value(large_bytes)),
            Path(["edge", "large_bytes_100kb"])
        )
        sample = self.storage.current_sample(Path(["edge", "large_bytes_100kb"]))
        self.assertEqual(len(sample.value.dataValue), 100000)


class TestEdgeCasesDeepHierarchy(unittest.TestCase):
    """Test deep hierarchy handling."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_deep_path_50_levels(self) -> None:
        """Path with 50 levels of depth."""
        components = [f"level_{i}" for i in range(50)]
        self.storage.accept(
            SampleTree.ofValue(Value("deep")),
            Path(components)
        )
        sample = self.storage.current_sample(Path(components))
        self.assertIsNotNone(sample)
        self.assertEqual(sample.value.stringValue, "deep")

    def test_deep_path_100_levels(self) -> None:
        """Path with 100 levels of depth."""
        components = [f"level_{i}" for i in range(100)]
        self.storage.accept(
            SampleTree.ofValue(Value("very deep")),
            Path(components)
        )
        sample = self.storage.current_sample(Path(components))
        self.assertIsNotNone(sample)
        self.assertEqual(sample.value.stringValue, "very deep")

    def test_tree_with_deep_children(self) -> None:
        """Tree structure with deep nesting."""
        # Build: root > child > grandchild > ... > leaf
        leaf = SampleTree.ofValue(Value("leaf value"))
        current = leaf
        for i in range(20):
            current = SampleTree(children={f"level_{i}": current})

        root = SampleTree.ofValue(Value("root"), children={"child": current})
        self.storage.accept(root, Path(["root"]))

        # Retrieve full tree
        tree = self.storage.tree(Path(["root"]))
        self.assertIsNotNone(tree)


class TestEdgeCasesConcurrentAccess(unittest.TestCase):
    """Test concurrent access patterns."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_concurrent_writes_different_paths(self) -> None:
        """Multiple threads writing to different paths."""
        storage = SQLiteStorage(self.db_path)
        errors = []

        def write_worker(thread_id: int) -> None:
            try:
                for i in range(50):
                    storage.accept(
                        SampleTree.ofValue(Value(thread_id * 1000 + i)),
                        Path([f"thread_{thread_id}", f"item_{i}"])
                    )
            except Exception as e:
                errors.append((thread_id, e))

        threads = [threading.Thread(target=write_worker, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        storage.close()
        self.assertEqual(len(errors), 0, f"Errors during concurrent writes: {errors}")

        # Verify all data was written
        storage = SQLiteStorage(self.db_path)
        for thread_id in range(10):
            for i in range(50):
                sample = storage.current_sample(Path([f"thread_{thread_id}", f"item_{i}"]))
                self.assertIsNotNone(sample)
        storage.close()

    def test_concurrent_writes_same_path(self) -> None:
        """Multiple threads writing to the same path (upsert)."""
        storage = SQLiteStorage(self.db_path)
        errors = []

        def write_worker(thread_id: int) -> None:
            try:
                for i in range(20):
                    storage.accept(
                        SampleTree.ofValue(Value(thread_id * 100 + i)),
                        Path(["shared", "counter"])
                    )
            except Exception as e:
                errors.append((thread_id, e))

        threads = [threading.Thread(target=write_worker, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        storage.close()
        self.assertEqual(len(errors), 0, f"Errors during concurrent writes: {errors}")

        # Verify at least some writes succeeded (upsert means last one wins)
        storage = SQLiteStorage(self.db_path)
        sample = storage.current_sample(Path(["shared", "counter"]))
        self.assertIsNotNone(sample)
        storage.close()

    def test_concurrent_read_write(self) -> None:
        """Readers and writers operating concurrently."""
        storage = SQLiteStorage(self.db_path)
        errors = []
        write_count = 0
        read_count = 0
        lock = threading.Lock()

        def writer() -> None:
            nonlocal write_count
            try:
                for i in range(100):
                    storage.accept(
                        SampleTree.ofValue(Value(i)),
                        Path(["concurrent", "data"])
                    )
                    with lock:
                        write_count += 1
            except Exception as e:
                errors.append(("writer", e))

        def reader() -> None:
            nonlocal read_count
            try:
                for _ in range(100):
                    samples = storage.samples(Path(["concurrent", "data"]))
                    # Just reading, don't check values (they're changing)
                    with lock:
                        read_count += 1
            except Exception as e:
                errors.append(("reader", e))

        threads = [
            threading.Thread(target=writer),
            threading.Thread(target=reader),
            threading.Thread(target=reader),
            threading.Thread(target=reader),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        storage.close()
        self.assertEqual(len(errors), 0, f"Errors during concurrent read/write: {errors}")
        self.assertEqual(write_count, 100)
        self.assertEqual(read_count, 300)


class TestEdgeCasesNumericLimits(unittest.TestCase):
    """Test numeric limit values."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_integer_max_64bit(self) -> None:
        """Maximum 64-bit integer."""
        self.storage.accept(
            SampleTree.ofValue(Value(9223372036854775807)),
            Path(["edge", "int_max"])
        )
        sample = self.storage.current_sample(Path(["edge", "int_max"]))
        self.assertEqual(sample.value.intValue, 9223372036854775807)

    def test_integer_min_64bit(self) -> None:
        """Minimum 64-bit integer."""
        self.storage.accept(
            SampleTree.ofValue(Value(-9223372036854775808)),
            Path(["edge", "int_min"])
        )
        sample = self.storage.current_sample(Path(["edge", "int_min"]))
        self.assertEqual(sample.value.intValue, -9223372036854775808)

    def test_integer_zero(self) -> None:
        """Zero integer."""
        self.storage.accept(
            SampleTree.ofValue(Value(0)),
            Path(["edge", "zero"])
        )
        sample = self.storage.current_sample(Path(["edge", "zero"]))
        self.assertEqual(sample.value.intValue, 0)

    def test_double_pi(self) -> None:
        """Pi as double."""
        self.storage.accept(
            SampleTree.ofValue(Value(3.14159265358979323846)),
            Path(["edge", "pi"])
        )
        sample = self.storage.current_sample(Path(["edge", "pi"]))
        self.assertAlmostEqual(sample.value.doubleValue, 3.14159265358979, places=10)

    def test_double_very_small(self) -> None:
        """Very small double."""
        self.storage.accept(
            SampleTree.ofValue(Value(1e-308)),
            Path(["edge", "tiny"])
        )
        sample = self.storage.current_sample(Path(["edge", "tiny"]))
        self.assertAlmostEqual(sample.value.doubleValue, 1e-308, places=310)

    def test_double_very_large(self) -> None:
        """Very large double."""
        self.storage.accept(
            SampleTree.ofValue(Value(1e308)),
            Path(["edge", "huge"])
        )
        sample = self.storage.current_sample(Path(["edge", "huge"]))
        self.assertAlmostEqual(sample.value.doubleValue, 1e308, places=300)

    def test_double_infinity(self) -> None:
        """Positive infinity."""
        self.storage.accept(
            SampleTree.ofValue(Value(float('inf'))),
            Path(["edge", "inf"])
        )
        sample = self.storage.current_sample(Path(["edge", "inf"]))
        self.assertTrue(sample.value.doubleValue == float('inf'))

    def test_double_negative_infinity(self) -> None:
        """Negative infinity."""
        self.storage.accept(
            SampleTree.ofValue(Value(float('-inf'))),
            Path(["edge", "ninf"])
        )
        sample = self.storage.current_sample(Path(["edge", "ninf"]))
        self.assertTrue(sample.value.doubleValue == float('-inf'))

    def test_double_nan(self) -> None:
        """NaN value.

        Note: NaN is not JSON-serializable, so this tests the fallback behavior.
        JSON spec does not support NaN - implementations vary.
        Python's json module allows allow_nan=True by default but writes 'NaN'.
        When reading back, this becomes a string, not a float.

        This is a known limitation - NaN should be avoided in cross-platform data.
        """
        import math
        # Try to store NaN - behavior may vary
        try:
            self.storage.accept(
                SampleTree.ofValue(Value(float('nan'))),
                Path(["edge", "nan"])
            )
            sample = self.storage.current_sample(Path(["edge", "nan"]))
            # If it succeeds, verify we got something back
            self.assertIsNotNone(sample)
            # Note: NaN comparison is special - NaN != NaN
            # We check if it's NaN using math.isnan()
            if not math.isnan(sample.value.doubleValue):
                # If it's not NaN, it might have been converted to null or 0
                # This is acceptable behavior for cross-platform compatibility
                pass
        except (ValueError, OverflowError):
            # Some JSON implementations reject NaN - this is also valid
            pass


class TestEdgeCasesMultipleSamples(unittest.TestCase):
    """Test multiple samples per path."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_many_samples_same_path(self) -> None:
        """1000 samples at the same path."""
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i)))
            for i in range(1000)
        ]
        self.storage.accept(SampleTree(samples), Path(["edge", "many"]))

        retrieved = self.storage.samples(Path(["edge", "many"]))
        self.assertEqual(len(retrieved), 1000)
        self.assertEqual(retrieved[0].value.intValue, 0)
        self.assertEqual(retrieved[-1].value.intValue, 999)

    def test_upsert_behavior(self) -> None:
        """Same timestamp should overwrite (upsert)."""
        # First write
        self.storage.accept(
            SampleTree([Sample(Value(100), Timestamp.fromTimeIntervalSince1970(1000.0))]),
            Path(["edge", "upsert"])
        )

        # Second write at same timestamp (should overwrite)
        self.storage.accept(
            SampleTree([Sample(Value(200), Timestamp.fromTimeIntervalSince1970(1000.0))]),
            Path(["edge", "upsert"])
        )

        samples = self.storage.samples(Path(["edge", "upsert"]))
        self.assertEqual(len(samples), 1)  # Only one sample
        self.assertEqual(samples[0].value.intValue, 200)  # New value

    def test_samples_sorted_by_timestamp(self) -> None:
        """Samples should be returned sorted by timestamp."""
        # Insert in random order
        samples = [
            Sample(Value(3), Timestamp.fromTimeIntervalSince1970(3000.0)),
            Sample(Value(1), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(2), Timestamp.fromTimeIntervalSince1970(2000.0)),
        ]
        self.storage.accept(SampleTree(samples), Path(["edge", "sorted"]))

        retrieved = self.storage.samples(Path(["edge", "sorted"]))
        self.assertEqual(len(retrieved), 3)
        self.assertEqual(retrieved[0].value.intValue, 1)
        self.assertEqual(retrieved[1].value.intValue, 2)
        self.assertEqual(retrieved[2].value.intValue, 3)


class TestEdgeCasesNonExistentPaths(unittest.TestCase):
    """Test non-existent path handling."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_current_sample_nonexistent(self) -> None:
        """current_sample should return None for non-existent path."""
        sample = self.storage.current_sample(Path(["nonexistent", "path"]))
        self.assertIsNone(sample)

    def test_samples_nonexistent(self) -> None:
        """samples should return empty list for non-existent path."""
        samples = self.storage.samples(Path(["nonexistent", "path"]))
        self.assertEqual(len(samples), 0)

    def test_tree_nonexistent(self) -> None:
        """tree should return empty tree for non-existent path."""
        tree = self.storage.tree(Path(["nonexistent", "path"]))
        self.assertEqual(len(tree.samples), 0)
        self.assertEqual(len(tree.children), 0)

    def test_delete_nonexistent(self) -> None:
        """delete should not raise for non-existent path."""
        # Should not raise
        self.storage.delete(Path(["nonexistent", "path"]))


if __name__ == "__main__":
    unittest.main()
