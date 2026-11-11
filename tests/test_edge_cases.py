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

import asyncio
import os
import shutil
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed

from soil.data import Path, Sample, SampleTree, Timestamp, Value, ValueType

from soil_sqlite import SQLiteStorage


class TestEdgeCasesEmptyValues(unittest.IsolatedAsyncioTestCase):
    """Test empty value handling."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_empty_string(self) -> None:
        """Empty string should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value("")),
            Path(["edge", "empty_string"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "empty_string"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.STRING)
        self.assertEqual(sample.value.stringValue, "")

    async def test_empty_list(self) -> None:
        """Empty list should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value([])),
            Path(["edge", "empty_list"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "empty_list"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.LIST)
        self.assertEqual(sample.value.listValue, [])

    async def test_empty_map(self) -> None:
        """Empty map should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value({})),
            Path(["edge", "empty_map"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "empty_map"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.MAP)
        self.assertEqual(sample.value.mapValue, {})

    async def test_null_value(self) -> None:
        """Null value should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value(None)),
            Path(["edge", "null"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "null"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.NONE)


class TestEdgeCasesSpecialCharacters(unittest.IsolatedAsyncioTestCase):
    """Test special character handling."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_string_with_newline(self) -> None:
        """String with newline character."""
        request = self.storage.accept(
            SampleTree.ofValue(Value("line1\nline2")),
            Path(["edge", "newline"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "newline"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.stringValue, "line1\nline2")

    async def test_string_with_tab(self) -> None:
        """String with tab character."""
        request = self.storage.accept(
            SampleTree.ofValue(Value("col1\tcol2")),
            Path(["edge", "tab"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "tab"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.stringValue, "col1\tcol2")

    async def test_string_with_backslash(self) -> None:
        """String with backslash character."""
        request = self.storage.accept(
            SampleTree.ofValue(Value("path\\to\\file")),
            Path(["edge", "backslash"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "backslash"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.stringValue, "path\\to\\file")

    async def test_string_with_quotes(self) -> None:
        """String with quotes (JSON special characters)."""
        request = self.storage.accept(
            SampleTree.ofValue(Value('He said "hello"')),
            Path(["edge", "quotes"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "quotes"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.stringValue, 'He said "hello"')

    async def test_string_with_json_special(self) -> None:
        """String with JSON special characters."""
        request = self.storage.accept(
            SampleTree.ofValue(Value('{"key": "value"}')),
            Path(["edge", "json"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "json"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.stringValue, '{"key": "value"}')


class TestEdgeCasesUnicode(unittest.IsolatedAsyncioTestCase):
    """Test Unicode and emoji handling."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_unicode_string(self) -> None:
        """Unicode string should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value("Hello 世界")),
            Path(["edge", "unicode"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "unicode"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.stringValue, "Hello 世界")

    async def test_emoji_string(self) -> None:
        """Emoji string should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value("Hello 🌍 World 🎉")),
            Path(["edge", "emoji"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "emoji"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.stringValue, "Hello 🌍 World 🎉")

    async def test_unicode_path_components(self) -> None:
        """Unicode path components should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value(42)),
            Path(["世界", "emoji", "🎉"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["世界", "emoji", "🎉"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.intValue, 42)

    async def test_emoji_path_components(self) -> None:
        """Emoji path components should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value(100)),
            Path(["emoji", "🎉", "path"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["emoji", "🎉", "path"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.intValue, 100)


class TestEdgeCasesSpecialKeys(unittest.IsolatedAsyncioTestCase):
    """Test special key handling in maps."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_dot_in_key(self) -> None:
        """Map keys with dots should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value({"key.with.dots": Value(42)})),
            Path(["edge", "dot_key"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "dot_key"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.mapValue["key.with.dots"].intValue, 42)

    async def test_slash_in_key(self) -> None:
        """Map keys with slashes should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value({"key/with/slash": Value(42)})),
            Path(["edge", "slash_key"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "slash_key"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.mapValue["key/with/slash"].intValue, 42)

    async def test_empty_string_key(self) -> None:
        """Empty string as map key should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value({"": Value(42)})),
            Path(["edge", "empty_key"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "empty_key"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.mapValue[""].intValue, 42)

    async def test_space_in_key(self) -> None:
        """Map keys with spaces should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value({"key with spaces": Value(42)})),
            Path(["edge", "space_key"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "space_key"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.mapValue["key with spaces"].intValue, 42)

    async def test_unicode_keys(self) -> None:
        """Unicode map keys should be stored and retrieved."""
        request = self.storage.accept(
            SampleTree.ofValue(Value({" Schlüssel ": Value(42)})),
            Path(["edge", "unicode_key"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "unicode_key"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.mapValue[" Schlüssel "].intValue, 42)


class TestEdgeCasesLargeValues(unittest.IsolatedAsyncioTestCase):
    """Test large value handling."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_large_string_100kb(self) -> None:
        """Large string (100KB) should be stored and retrieved."""
        large_string = "x" * (100 * 1024)  # 100KB
        request = self.storage.accept(
            SampleTree.ofValue(Value(large_string)),
            Path(["edge", "large_string"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "large_string"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.stringValue, large_string)
        self.assertEqual(len(sample.value.stringValue), 100 * 1024)

    async def test_large_bytes_100kb(self) -> None:
        """Large bytes (100KB) should be stored and retrieved."""
        large_bytes = b"x" * (100 * 1024)  # 100KB
        request = self.storage.accept(
            SampleTree.ofValue(Value(large_bytes)),
            Path(["edge", "large_bytes"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "large_bytes"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.dataValue, large_bytes)
        self.assertEqual(len(sample.value.dataValue), 100 * 1024)

    async def test_large_list_1000_items(self) -> None:
        """Large list (1000 items) should be stored and retrieved."""
        large_list = Value([Value(i) for i in range(1000)])
        request = self.storage.accept(
            SampleTree.ofValue(large_list),
            Path(["edge", "large_list"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "large_list"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.LIST)
        self.assertEqual(len(sample.value.listValue), 1000)
        self.assertEqual(sample.value.listValue[0].intValue, 0)
        self.assertEqual(sample.value.listValue[999].intValue, 999)

    async def test_large_map_500_keys(self) -> None:
        """Large map (500 keys) should be stored and retrieved."""
        large_map = Value({f"key_{i}": Value(i) for i in range(500)})
        request = self.storage.accept(
            SampleTree.ofValue(large_map),
            Path(["edge", "large_map"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "large_map"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.MAP)
        self.assertEqual(len(sample.value.mapValue), 500)
        self.assertEqual(sample.value.mapValue["key_0"].intValue, 0)
        self.assertEqual(sample.value.mapValue["key_499"].intValue, 499)


class TestEdgeCasesDeepHierarchy(unittest.IsolatedAsyncioTestCase):
    """Test deep hierarchy handling."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_deep_hierarchy(self) -> None:
        """Deep hierarchy (10 levels) should be stored and retrieved."""
        # Create a deep tree: a/b/c/d/e/f/g/h/i/j
        # Build from leaf up: leaf has sample, each parent wraps the previous
        leaf = SampleTree.ofValue(Value(42))
        current = leaf
        for component in ["j", "i", "h", "g", "f", "e", "d", "c", "b", "a"]:
            current = SampleTree(children={component: current})

        # Store at root (empty path) since the full path is part of the tree structure
        request = self.storage.accept(current, Path([]))
        await request.wait()

        # Verify we can retrieve the deep tree
        result = await self.storage.tree(Path(["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"]))
        # The result should have the sample since we're retrieving at the leaf node
        self.assertEqual(len(result.samples), 1)
        self.assertEqual(result.samples[0].value.intValue, 42)

    async def test_deep_tree_with_depth_limit(self) -> None:
        """Deep tree with depth limit should return appropriate subtree."""
        # Create: root/level1/level2/level3/leaf
        leaf = SampleTree.ofValue(Value(100))
        level3 = SampleTree(children={"leaf": leaf})
        level2 = SampleTree(children={"level3": level3})
        level1 = SampleTree(children={"level2": level2})
        root = SampleTree(children={"level1": level1})

        request = self.storage.accept(root, Path(["root"]))
        await request.wait()

        # Retrieve with depth=0 (only root samples, none in this case)
        result = await self.storage.tree(Path(["root"]), depth=0)
        self.assertEqual(len(result.children), 0)

        # Retrieve with depth=1 (root + level1)
        result = await self.storage.tree(Path(["root"]), depth=1)
        self.assertIn("level1", result.children)
        self.assertEqual(len(result.children["level1"].children), 0)

        # Retrieve with depth=2 (root + level1 + level2)
        result = await self.storage.tree(Path(["root"]), depth=2)
        self.assertIn("level1", result.children)
        self.assertIn("level2", result.children["level1"].children)


class TestEdgeCasesConcurrentAccess(unittest.IsolatedAsyncioTestCase):
    """Test concurrent access patterns."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_concurrent_writes(self) -> None:
        """Multiple concurrent writes should not corrupt data."""
        async def write_values(thread_id: int) -> None:
            for i in range(10):
                path = Path([f"thread_{thread_id}", f"key_{i}"])
                request = self.storage.accept(
                    SampleTree.ofValue(Value(thread_id * 100 + i)),
                    path
                )
                await request.wait()

        # Run 5 concurrent writers
        await asyncio.gather(*[write_values(i) for i in range(5)])

        # Verify each writer's data
        for thread_id in range(5):
            for i in range(10):
                path = Path([f"thread_{thread_id}", f"key_{i}"])
                sample = await self.storage.currentSample(path)
                self.assertIsNotNone(sample)
                assert sample is not None
                self.assertEqual(sample.value.intValue, thread_id * 100 + i)

    async def test_concurrent_reads_and_writes(self) -> None:
        """Concurrent reads and writes should not cause errors."""
        errors = []

        async def writer() -> None:
            try:
                for i in range(20):
                    path = Path(["concurrent", f"key_{i}"])
                    request = self.storage.accept(
                        SampleTree.ofValue(Value(i)),
                        path
                    )
                    await request.wait()
            except Exception as e:
                errors.append(("writer", e))

        async def reader() -> None:
            try:
                for _ in range(20):
                    path = Path(["concurrent"])
                    await self.storage.tree(path)
            except Exception as e:
                errors.append(("reader", e))

        await asyncio.gather(writer(), reader())

        self.assertEqual(len(errors), 0, f"Errors during concurrent access: {errors}")


class TestEdgeCasesNumericLimits(unittest.IsolatedAsyncioTestCase):
    """Test numeric value limits."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_max_int64(self) -> None:
        """Max int64 value should be stored and retrieved."""
        max_int64 = 9223372036854775807
        request = self.storage.accept(
            SampleTree.ofValue(Value(max_int64)),
            Path(["edge", "max_int"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "max_int"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.intValue, max_int64)

    async def test_min_int64(self) -> None:
        """Min int64 value should be stored and retrieved."""
        min_int64 = -9223372036854775808
        request = self.storage.accept(
            SampleTree.ofValue(Value(min_int64)),
            Path(["edge", "min_int"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "min_int"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.intValue, min_int64)

    async def test_large_double(self) -> None:
        """Large double value should be stored and retrieved."""
        large_double = 1.7976931348623157e308  # Close to max double
        request = self.storage.accept(
            SampleTree.ofValue(Value(large_double)),
            Path(["edge", "large_double"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "large_double"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.doubleValue, large_double)

    async def test_small_double(self) -> None:
        """Small double value should be stored and retrieved."""
        small_double = 2.2250738585072014e-308  # Close to min positive double
        request = self.storage.accept(
            SampleTree.ofValue(Value(small_double)),
            Path(["edge", "small_double"])
        )
        await request.wait()
        sample = await self.storage.currentSample(Path(["edge", "small_double"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertAlmostEqual(sample.value.doubleValue, small_double, places=290)


class TestEdgeCasesMultipleSamples(unittest.IsolatedAsyncioTestCase):
    """Test multiple samples per path."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_many_samples_same_path(self) -> None:
        """Many samples at same path should all be stored."""
        samples = [Sample(Value(i), Timestamp.fromTimeIntervalSince1970(float(i))) for i in range(100)]
        request = self.storage.accept(SampleTree(samples), Path(["edge", "many_samples"]))
        await request.wait()

        result = await self.storage.samples(Path(["edge", "many_samples"]))
        self.assertEqual(len(result), 100)
        self.assertEqual(result[0].value.intValue, 0)
        self.assertEqual(result[99].value.intValue, 99)

    async def test_samples_with_same_timestamp(self) -> None:
        """Samples with same timestamp should overwrite (UPSERT)."""
        ts = Timestamp.fromTimeIntervalSince1970(1000.0)
        request = self.storage.accept(SampleTree.ofValue(Value(1), timestamp=ts), Path(["edge", "upsert"]))
        await request.wait()
        request = self.storage.accept(SampleTree.ofValue(Value(2), timestamp=ts), Path(["edge", "upsert"]))
        await request.wait()

        result = await self.storage.samples(Path(["edge", "upsert"]))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].value.intValue, 2)


class TestEdgeCasesNonExistentPaths(unittest.IsolatedAsyncioTestCase):
    """Test non-existent path handling."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "edge_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_current_sample_nonexistent(self) -> None:
        """currentSample on nonexistent path should return None."""
        result = await self.storage.currentSample(Path(["nonexistent"]))
        self.assertIsNone(result)

    async def test_samples_nonexistent(self) -> None:
        """samples on nonexistent path should return empty list."""
        result = await self.storage.samples(Path(["nonexistent"]))
        self.assertEqual(result, [])

    async def test_tree_nonexistent(self) -> None:
        """tree on nonexistent path should return empty tree."""
        result = await self.storage.tree(Path(["nonexistent"]))
        self.assertEqual(len(result.samples), 0)
        self.assertEqual(len(result.children), 0)

    async def test_delete_nonexistent(self) -> None:
        """Delete on nonexistent path should not error."""
        request = self.storage.delete(Path(["nonexistent"]))
        await request.wait()  # Should not raise


if __name__ == "__main__":
    unittest.main()