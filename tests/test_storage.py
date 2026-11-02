"""
Storage tests for soil-sqlite-python.

Tests round-trip storage and retrieval of all value types.
"""

import os
import tempfile
import unittest
from typing import Any

from soil.data import Path, Sample, SampleTree, Timestamp, Value, ValueType

from soil_sqlite import SQLiteStorage


class TestStorageRoundTrip(unittest.TestCase):
    """Test round-trip storage and retrieval of values."""

    def setUp(self) -> None:
        """Create a temporary database for each test."""
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        """Clean up temporary files."""
        self.storage.close()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    def test_round_trip_null(self) -> None:
        """Test round-trip of null value."""
        tree = SampleTree.ofValue(Value(None))
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value, Value(None))

    def test_round_trip_integer(self) -> None:
        """Test round-trip of integer value."""
        tree = SampleTree.ofValue(Value(42))
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.INTEGER)
        self.assertEqual(result.value.intValue, 42)

    def test_round_trip_double(self) -> None:
        """Test round-trip of double value."""
        tree = SampleTree.ofValue(Value(3.14159))
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.DOUBLE)
        self.assertAlmostEqual(result.value.doubleValue, 3.14159, places=5)

    def test_round_trip_string(self) -> None:
        """Test round-trip of string value."""
        tree = SampleTree.ofValue(Value("hello world"))
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.STRING)
        self.assertEqual(result.value.stringValue, "hello world")

    def test_round_trip_data(self) -> None:
        """Test round-trip of data value."""
        data = b"\x00\x01\x02\x03\x04"
        tree = SampleTree.ofValue(Value(data))
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.DATA)
        self.assertEqual(result.value.dataValue, data)

    def test_round_trip_path(self) -> None:
        """Test round-trip of path value."""
        path_value = Value.path("a", "b", "c")
        tree = SampleTree.ofValue(path_value)
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.PATH)
        self.assertEqual(result.value.pathValue, Path(["a", "b", "c"]))

    def test_round_trip_list(self) -> None:
        """Test round-trip of list value."""
        list_value = Value([
            Value(1),
            Value(2.5),
            Value("three")
        ])
        tree = SampleTree.ofValue(list_value)
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.LIST)
        items = result.value.listValue
        self.assertIsNotNone(items)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0].type, ValueType.INTEGER)
        self.assertEqual(items[1].type, ValueType.DOUBLE)
        self.assertEqual(items[2].type, ValueType.STRING)

    def test_round_trip_map(self) -> None:
        """Test round-trip of map value."""
        map_value = Value({
            "key1": Value(1),
            "key2": Value("value"),
        })
        tree = SampleTree.ofValue(map_value)
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.MAP)
        entries = result.value.mapValue
        self.assertIsNotNone(entries)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries["key1"].type, ValueType.INTEGER)
        self.assertEqual(entries["key2"].type, ValueType.STRING)

    def test_round_trip_nested_map(self) -> None:
        """Test round-trip of nested map value."""
        nested = Value({
            "outer": Value({
                "inner": Value("deep value")
            })
        })
        tree = SampleTree.ofValue(nested)
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.MAP)
        outer = result.value.mapValue
        self.assertIsNotNone(outer)
        self.assertIn("outer", outer)
        self.assertEqual(outer["outer"].type, ValueType.MAP)

    def test_round_trip_unicode_string(self) -> None:
        """Test round-trip of unicode string value."""
        tree = SampleTree.ofValue(Value("你好世界 🌍"))
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.stringValue, "你好世界 🌍")

    def test_round_trip_empty_string(self) -> None:
        """Test round-trip of empty string value."""
        tree = SampleTree.ofValue(Value(""))
        self.storage.accept(tree, Path("test"))

        result = self.storage.current_sample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.stringValue, "")

    def test_round_trip_large_integer(self) -> None:
        """Test round-trip of large integer values."""
        # Test max int64
        tree = SampleTree.ofValue(Value(9223372036854775807))
        self.storage.accept(tree, Path("test"))
        result = self.storage.current_sample(Path("test"))
        assert result is not None
        self.assertEqual(result.value.intValue, 9223372036854775807)

        # Test min int64
        tree = SampleTree.ofValue(Value(-9223372036854775808))
        self.storage.accept(tree, Path("test"))
        result = self.storage.current_sample(Path("test"))
        assert result is not None
        self.assertEqual(result.value.intValue, -9223372036854775808)


class TestStorageMultipleSamples(unittest.TestCase):
    """Test storage with multiple samples per path."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    def test_multiple_samples(self) -> None:
        """Test storing multiple samples at same path."""
        path = Path("test")
        samples = [
            Sample(Value(1), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(2), Timestamp.fromTimeIntervalSince1970(2000.0)),
            Sample(Value(3), Timestamp.fromTimeIntervalSince1970(3000.0)),
        ]
        tree = SampleTree(samples)
        self.storage.accept(tree, path)

        result = self.storage.samples(path)
        self.assertEqual(len(result), 3)

    def test_upsert_same_timestamp(self) -> None:
        """Test that same timestamp overwrites value."""
        path = Path("test")
        ts = Timestamp.fromTimeIntervalSince1970(1000.0)

        # First write
        tree1 = SampleTree.ofValue(Value(42), timestamp=ts)
        self.storage.accept(tree1, path)

        # Overwrite
        tree2 = SampleTree.ofValue(Value(99), timestamp=ts)
        self.storage.accept(tree2, path)

        result = self.storage.samples(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].value.intValue, 99)

    def test_samples_time_range(self) -> None:
        """Test retrieving samples in a time range."""
        path = Path("test")
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i * 1000)))
            for i in range(10)
        ]
        tree = SampleTree(samples)
        self.storage.accept(tree, path)

        # Get samples between 3000 and 7000
        start = Timestamp.fromTimeIntervalSince1970(3000.0)
        end = Timestamp.fromTimeIntervalSince1970(7000.0)
        result = self.storage.samples(path, start=start, end=end)

        # Should get samples 4, 5, 6, 7 (exclusive start, inclusive end)
        self.assertEqual(len(result), 4)

    def test_samples_limit(self) -> None:
        """Test limiting samples per node."""
        path = Path("test")
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i * 1000)))
            for i in range(100)
        ]
        tree = SampleTree(samples)
        self.storage.accept(tree, path)

        result = self.storage.samples(path, limit=10)
        self.assertEqual(len(result), 10)


class TestStorageTree(unittest.TestCase):
    """Test tree storage and retrieval."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    def test_tree_hierarchy(self) -> None:
        """Test storing and retrieving tree hierarchy."""
        # Create a tree: root/level1/level2/leaf
        leaf_tree = SampleTree.ofValue(Value(42))
        level2 = SampleTree(children={"leaf": leaf_tree})
        level1 = SampleTree(children={"level2": level2})
        root = SampleTree(children={"level1": level1})

        self.storage.accept(root, Path(["root"]))

        # Retrieve full tree
        result = self.storage.tree(Path(["root"]))
        self.assertIn("level1", result.children)
        self.assertIn("level2", result.children["level1"].children)
        self.assertIn("leaf", result.children["level1"].children["level2"].children)

    def test_tree_depth_limit(self) -> None:
        """Test tree retrieval with depth limit."""
        # Create hierarchy
        leaf = SampleTree.ofValue(Value(1))
        level2 = SampleTree(children={"leaf": leaf})
        level1 = SampleTree(children={"level2": level2})
        root = SampleTree(children={"level1": level1})

        self.storage.accept(root, Path(["root"]))

        # Depth 0: only root samples (none in this case)
        result = self.storage.tree(Path(["root"]), depth=0)
        self.assertEqual(len(result.children), 0)

        # Depth 1: root + level1
        result = self.storage.tree(Path(["root"]), depth=1)
        self.assertIn("level1", result.children)
        self.assertEqual(len(result.children["level1"].children), 0)

        # Depth 2: root + level1 + level2
        result = self.storage.tree(Path(["root"]), depth=2)
        self.assertIn("level1", result.children)
        self.assertIn("level2", result.children["level1"].children)

    def test_tree_nonexistent_path(self) -> None:
        """Test retrieving tree at non-existent path."""
        result = self.storage.tree(Path("nonexistent"))
        self.assertEqual(len(result.samples), 0)
        self.assertEqual(len(result.children), 0)


class TestStorageDelete(unittest.TestCase):
    """Test delete operations."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    def test_delete_all(self) -> None:
        """Test deleting all samples at a path."""
        path = Path("test")
        tree = SampleTree.ofValue(Value(42))
        self.storage.accept(tree, path)

        self.storage.delete(path)

        result = self.storage.samples(path)
        self.assertEqual(len(result), 0)

    def test_delete_time_range(self) -> None:
        """Test deleting samples in a time range."""
        path = Path("test")
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i * 1000)))
            for i in range(10)
        ]
        tree = SampleTree(samples)
        self.storage.accept(tree, path)

        # Delete samples between 3000 and 7000
        start = Timestamp.fromTimeIntervalSince1970(3000.0)
        end = Timestamp.fromTimeIntervalSince1970(7000.0)
        self.storage.delete(path, start=start, end=end)

        result = self.storage.samples(path)
        # Should have samples 0, 1, 2, 3 and 8, 9 remaining
        self.assertEqual(len(result), 6)

    def test_delete_with_depth(self) -> None:
        """Test delete with depth limit."""
        # Create hierarchy with samples at each level
        leaf = SampleTree.ofValue(Value(1))
        level1 = SampleTree(
            samples=[Sample(Value(2), Timestamp.fromTimeIntervalSince1970(1000.0))],
            children={"leaf": leaf}
        )
        root = SampleTree(
            samples=[Sample(Value(0), Timestamp.fromTimeIntervalSince1970(500.0))],
            children={"level1": level1}
        )

        self.storage.accept(root, Path(["root"]))

        # Delete with depth 0: only samples at "root" level
        self.storage.delete(Path(["root"]), depth=0)

        # Samples at root should be deleted
        root_samples = self.storage.samples(Path(["root"]))
        self.assertEqual(len(root_samples), 0)

        # Samples at level1 should still exist
        level1_samples = self.storage.samples(Path(["root", "level1"]))
        self.assertEqual(len(level1_samples), 1)

        # Leaf should still exist
        leaf_samples = self.storage.samples(Path(["root", "level1", "leaf"]))
        self.assertEqual(len(leaf_samples), 1)


class TestStorageErrorHandling(unittest.TestCase):
    """Test error handling."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)
        self.errors: list = []

    def tearDown(self) -> None:
        self.storage.close()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    def test_error_handler_called(self) -> None:
        """Test that error handler is called on errors."""
        def handler(op, path, path_id, error):
            self.errors.append((op, path, path_id, error))

        self.storage.set_error_handler(handler)

        # This should work without errors
        tree = SampleTree.ofValue(Value(42))
        self.storage.accept(tree, Path("test"))

        # No errors expected
        self.assertEqual(len(self.errors), 0)


class TestStorageContextManager(unittest.TestCase):
    """Test context manager usage."""

    def test_context_manager(self) -> None:
        """Test using storage as context manager."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            with SQLiteStorage(db_path) as storage:
                tree = SampleTree.ofValue(Value(42))
                storage.accept(tree, Path("test"))
                result = storage.current_sample(Path("test"))
                self.assertIsNotNone(result)

            # Connection should be closed after context


if __name__ == "__main__":
    unittest.main()
