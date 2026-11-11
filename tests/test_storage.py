"""
Storage tests for soil-sqlite-python.

Tests round-trip storage and retrieval of all value types.
"""

import asyncio
import os
import tempfile
import unittest
from typing import Any

from soil.data import Path, Sample, SampleTree, Timestamp, Value, ValueType

from soil_sqlite import SQLiteStorage


class TestStorageRoundTrip(unittest.IsolatedAsyncioTestCase):
    """Test round-trip storage and retrieval of values."""

    async def asyncSetUp(self) -> None:
        """Create a temporary database for each test."""
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        """Clean up temporary files."""
        await self.storage.shutdown()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    async def test_round_trip_null(self) -> None:
        """Test round-trip of null value."""
        tree = SampleTree.ofValue(Value(None))
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value, Value(None))

    async def test_round_trip_integer(self) -> None:
        """Test round-trip of integer value."""
        tree = SampleTree.ofValue(Value(42))
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.INTEGER)
        self.assertEqual(result.value.intValue, 42)

    async def test_round_trip_double(self) -> None:
        """Test round-trip of double value."""
        tree = SampleTree.ofValue(Value(3.14159))
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.DOUBLE)
        self.assertAlmostEqual(result.value.doubleValue, 3.14159, places=5)

    async def test_round_trip_string(self) -> None:
        """Test round-trip of string value."""
        tree = SampleTree.ofValue(Value("hello world"))
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.STRING)
        self.assertEqual(result.value.stringValue, "hello world")

    async def test_round_trip_data(self) -> None:
        """Test round-trip of data value."""
        data = b"\x00\x01\x02\x03\x04"
        tree = SampleTree.ofValue(Value(data))
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.DATA)
        self.assertEqual(result.value.dataValue, data)

    async def test_round_trip_path(self) -> None:
        """Test round-trip of path value."""
        path_value = Value.path("a", "b", "c")
        tree = SampleTree.ofValue(path_value)
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.PATH)
        self.assertEqual(result.value.pathValue, Path(["a", "b", "c"]))

    async def test_round_trip_list(self) -> None:
        """Test round-trip of list value."""
        list_value = Value([
            Value(1),
            Value(2.5),
            Value("three")
        ])
        tree = SampleTree.ofValue(list_value)
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.LIST)
        items = result.value.listValue
        self.assertIsNotNone(items)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0].type, ValueType.INTEGER)
        self.assertEqual(items[1].type, ValueType.DOUBLE)
        self.assertEqual(items[2].type, ValueType.STRING)

    async def test_round_trip_map(self) -> None:
        """Test round-trip of map value."""
        map_value = Value({
            "key1": Value(1),
            "key2": Value("value"),
        })
        tree = SampleTree.ofValue(map_value)
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.MAP)
        entries = result.value.mapValue
        self.assertIsNotNone(entries)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries["key1"].type, ValueType.INTEGER)
        self.assertEqual(entries["key2"].type, ValueType.STRING)

    async def test_round_trip_nested_map(self) -> None:
        """Test round-trip of nested map value."""
        nested = Value({
            "outer": Value({
                "inner": Value("deep value")
            })
        })
        tree = SampleTree.ofValue(nested)
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.MAP)
        outer = result.value.mapValue
        self.assertIsNotNone(outer)
        self.assertIn("outer", outer)
        self.assertEqual(outer["outer"].type, ValueType.MAP)

    async def test_round_trip_unicode_string(self) -> None:
        """Test round-trip of unicode string value."""
        tree = SampleTree.ofValue(Value("你好世界 🌍"))
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.stringValue, "你好世界 🌍")

    async def test_round_trip_empty_string(self) -> None:
        """Test round-trip of empty string value."""
        tree = SampleTree.ofValue(Value(""))
        request = self.storage.accept(tree, Path("test"))
        await request.wait()

        result = await self.storage.currentSample(Path("test"))
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.stringValue, "")

    async def test_round_trip_large_integer(self) -> None:
        """Test round-trip of large integer values."""
        # Test max int64
        tree = SampleTree.ofValue(Value(9223372036854775807))
        request = self.storage.accept(tree, Path("test"))
        await request.wait()
        result = await self.storage.currentSample(Path("test"))
        assert result is not None
        self.assertEqual(result.value.intValue, 9223372036854775807)

        # Test min int64
        tree = SampleTree.ofValue(Value(-9223372036854775808))
        request = self.storage.accept(tree, Path("test"))
        await request.wait()
        result = await self.storage.currentSample(Path("test"))
        assert result is not None
        self.assertEqual(result.value.intValue, -9223372036854775808)


class TestStorageMultipleSamples(unittest.IsolatedAsyncioTestCase):
    """Test storage with multiple samples per path."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    async def test_multiple_samples(self) -> None:
        """Test storing multiple samples at same path."""
        path = Path("test")
        samples = [
            Sample(Value(1), Timestamp.fromTimeIntervalSince1970(1000.0)),
            Sample(Value(2), Timestamp.fromTimeIntervalSince1970(2000.0)),
            Sample(Value(3), Timestamp.fromTimeIntervalSince1970(3000.0)),
        ]
        tree = SampleTree(samples)
        request = self.storage.accept(tree, path)
        await request.wait()

        result = await self.storage.samples(path)
        self.assertEqual(len(result), 3)

    async def test_upsert_same_timestamp(self) -> None:
        """Test that same timestamp overwrites value."""
        path = Path("test")
        ts = Timestamp.fromTimeIntervalSince1970(1000.0)

        # First write
        tree1 = SampleTree.ofValue(Value(42), timestamp=ts)
        request1 = self.storage.accept(tree1, path)
        await request1.wait()

        # Overwrite
        tree2 = SampleTree.ofValue(Value(99), timestamp=ts)
        request2 = self.storage.accept(tree2, path)
        await request2.wait()

        result = await self.storage.samples(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].value.intValue, 99)

    async def test_samples_time_range(self) -> None:
        """Test retrieving samples in a time range."""
        path = Path("test")
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i * 1000)))
            for i in range(10)
        ]
        tree = SampleTree(samples)
        request = self.storage.accept(tree, path)
        await request.wait()

        # Get samples between 3000 and 7000
        start = Timestamp.fromTimeIntervalSince1970(3000.0)
        end = Timestamp.fromTimeIntervalSince1970(7000.0)
        result = await self.storage.samples(path, start=start, end=end)

        # Should get samples 4, 5, 6, 7 (exclusive start, inclusive end)
        self.assertEqual(len(result), 4)

    async def test_samples_limit(self) -> None:
        """Test limiting samples per node."""
        path = Path("test")
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i * 1000)))
            for i in range(100)
        ]
        tree = SampleTree(samples)
        request = self.storage.accept(tree, path)
        await request.wait()

        result = await self.storage.samples(path, limit=10)
        self.assertEqual(len(result), 10)


class TestStorageTree(unittest.IsolatedAsyncioTestCase):
    """Test tree storage and retrieval."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    async def test_tree_hierarchy(self) -> None:
        """Test storing and retrieving tree hierarchy."""
        # Create a tree: root/level1/level2/leaf
        leaf_tree = SampleTree.ofValue(Value(42))
        level2 = SampleTree(children={"leaf": leaf_tree})
        level1 = SampleTree(children={"level2": level2})
        root = SampleTree(children={"level1": level1})

        request = self.storage.accept(root, Path(["root"]))
        await request.wait()

        # Retrieve full tree
        result = await self.storage.tree(Path(["root"]))
        self.assertIn("level1", result.children)
        self.assertIn("level2", result.children["level1"].children)
        self.assertIn("leaf", result.children["level1"].children["level2"].children)

    async def test_tree_depth_limit(self) -> None:
        """Test tree retrieval with depth limit."""
        # Create hierarchy
        leaf = SampleTree.ofValue(Value(1))
        level2 = SampleTree(children={"leaf": leaf})
        level1 = SampleTree(children={"level2": level2})
        root = SampleTree(children={"level1": level1})

        request = self.storage.accept(root, Path(["root"]))
        await request.wait()

        # Depth 0: only root samples (none in this case)
        result = await self.storage.tree(Path(["root"]), depth=0)
        self.assertEqual(len(result.children), 0)

        # Depth 1: root + level1
        result = await self.storage.tree(Path(["root"]), depth=1)
        self.assertIn("level1", result.children)
        self.assertEqual(len(result.children["level1"].children), 0)

        # Depth 2: root + level1 + level2
        result = await self.storage.tree(Path(["root"]), depth=2)
        self.assertIn("level1", result.children)
        self.assertIn("level2", result.children["level1"].children)

    async def test_tree_nonexistent_path(self) -> None:
        """Test retrieving tree at non-existent path."""
        result = await self.storage.tree(Path("nonexistent"))
        self.assertEqual(len(result.samples), 0)
        self.assertEqual(len(result.children), 0)


class TestStorageDelete(unittest.IsolatedAsyncioTestCase):
    """Test delete operations."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    async def test_delete_all(self) -> None:
        """Test deleting all samples at a path."""
        path = Path("test")
        tree = SampleTree.ofValue(Value(42))
        request = self.storage.accept(tree, path)
        await request.wait()

        delete_request = self.storage.delete(path)
        await delete_request.wait()

        result = await self.storage.samples(path)
        self.assertEqual(len(result), 0)

    async def test_delete_time_range(self) -> None:
        """Test deleting samples in a time range."""
        path = Path("test")
        samples = [
            Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i * 1000)))
            for i in range(10)
        ]
        tree = SampleTree(samples)
        request = self.storage.accept(tree, path)
        await request.wait()

        # Delete samples between 3000 and 7000
        start = Timestamp.fromTimeIntervalSince1970(3000.0)
        end = Timestamp.fromTimeIntervalSince1970(7000.0)
        delete_request = self.storage.delete(path, start=start, end=end)
        await delete_request.wait()

        result = await self.storage.samples(path)
        # Should have samples 0, 1, 2, 3 and 8, 9 remaining
        self.assertEqual(len(result), 6)

    async def test_delete_with_depth(self) -> None:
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

        request = self.storage.accept(root, Path(["root"]))
        await request.wait()

        # Delete with depth 0: only samples at "root" level
        delete_request = self.storage.delete(Path(["root"]), depth=0)
        await delete_request.wait()

        # Samples at root should be deleted
        root_samples = await self.storage.samples(Path(["root"]))
        self.assertEqual(len(root_samples), 0)

        # Samples at level1 should still exist
        level1_samples = await self.storage.samples(Path(["root", "level1"]))
        self.assertEqual(len(level1_samples), 1)

        # Leaf should still exist
        leaf_samples = await self.storage.samples(Path(["root", "level1", "leaf"]))
        self.assertEqual(len(leaf_samples), 1)


class TestStorageSubscriptions(unittest.IsolatedAsyncioTestCase):
    """Test subscription operations."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        try:
            os.unlink(self.db_path)
            os.rmdir(self.temp_dir)
        except Exception:
            pass

    async def test_include_exclude(self) -> None:
        """Test include and exclude subscription methods."""
        await self.storage.include(Path(["test"]), depth=None)
        self.assertTrue(await self.storage.isSubscribed(Path(["test"])))
        self.assertFalse(await self.storage.isSubscribed(Path(["other"])))

        await self.storage.exclude(Path(["test"]))
        self.assertFalse(await self.storage.isSubscribed(Path(["test"])))

    async def test_delete_rules(self) -> None:
        """Test deleteRules subscription method."""
        await self.storage.include(Path(["test"]), depth=None)
        self.assertTrue(await self.storage.isSubscribed(Path(["test"])))

        await self.storage.deleteRules(Path(["test"]))
        self.assertFalse(await self.storage.isSubscribed(Path(["test"])))


class TestStorageContextManager(unittest.IsolatedAsyncioTestCase):
    """Test context manager usage."""

    async def test_context_manager(self) -> None:
        """Test using storage as context manager."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            with SQLiteStorage(db_path) as storage:
                tree = SampleTree.ofValue(Value(42))
                request = storage.accept(tree, Path("test"))
                await request.wait()
                result = await storage.current_sample(Path("test"))
                self.assertIsNotNone(result)

            # Connection should be closed after context


if __name__ == "__main__":
    unittest.main()