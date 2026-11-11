"""
Swift Compatibility Tests for soil-sqlite-python.

These tests verify that soil-sqlite-python can read and write data in the
exact format used by soil-sqlite-swift (Swift's JSON encoding).

Swift JSON Format:
- Uses unkeyed container: [typeId, value]
- Type IDs: 0=null, 1=data, 2=integer, 3=double, 4=string, 5=path, 6=list, 7=map
- Nested values are recursively encoded

Example Swift JSON:
- Integer 42: [2, 42]
- Double 3.14: [3, 3.14]
- String "hello": [4, "hello"]
- List [1, 2.0]: [6, [[2, 1], [3, 2.0]]]
- Map {"a": 1}: [7, {"a": [2, 1]}]

These tests mirror the Swift tests in:
soil-sqlite-swift/Tests/SQLiteTests/StorageTests.swift
"""

import asyncio
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path as FsPath

from soil.data import Path, Sample, SampleTree, Timestamp, Value, ValueType

from soil_sqlite import SQLiteStorage
from soil_sqlite.encoding import JsonEncoding


# =============================================================================
# Test Data Generators (mirror Swift test data)
# =============================================================================

def make_swift_format_integer(value: int) -> list:
    """Create Swift JSON format for integer: [2, value]"""
    return [2, value]


def make_swift_format_double(value: float) -> list:
    """Create Swift JSON format for double: [3, value]"""
    return [3, value]


def make_swift_format_string(value: str) -> list:
    """Create Swift JSON format for string: [4, value]"""
    return [4, value]


def make_swift_format_data(value: bytes) -> list:
    """Create Swift JSON format for data: [1, base64]"""
    import base64
    return [1, base64.b64encode(value).decode('ascii')]


def make_swift_format_path(components: list[str]) -> list:
    """Create Swift JSON format for path: [5, [components]]"""
    return [5, components]


def make_swift_format_list(items: list[list]) -> list:
    """Create Swift JSON format for list: [6, [items]]"""
    return [6, items]


def make_swift_format_map(entries: dict[str, list]) -> list:
    """Create Swift JSON format for map: [7, {entries}]"""
    return [7, entries]


# =============================================================================
# Test Class
# =============================================================================

class TestSwiftCompatibility(unittest.IsolatedAsyncioTestCase):
    """
    Tests that verify soil-sqlite-python can read and write Swift-compatible data.

    These tests mirror the Swift tests from soil-sqlite-swift/Tests/SQLiteTests/
    """

    async def asyncSetUp(self) -> None:
        """Create a temporary database for each test."""
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "swift_compat_test.sqlite")
        self.storage = SQLiteStorage(self.db_path)

    async def asyncTearDown(self) -> None:
        """Clean up temporary files."""
        await self.storage.shutdown()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # -------------------------------------------------------------------------
    # Path Encoding Tests (mirrors Swift: testPathValues)
    # -------------------------------------------------------------------------

    async def test_path_values_simple(self) -> None:
        """Test path encoding: .path(["a", "b", "c"])"""
        from soil.data import Path as DataPath
        path_value = Value(DataPath(["a", "b", "c"]))
        request = self.storage.accept(
            SampleTree.ofValue(path_value),
            Path(["test", "path", "simple"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "path", "simple"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.PATH)
        self.assertEqual([str(c) for c in sample.value.pathValue], ["a", "b", "c"])

    async def test_path_values_empty(self) -> None:
        """Test empty path: .path([])"""
        from soil.data import Path as DataPath
        path_value = Value(DataPath([]))
        request = self.storage.accept(
            SampleTree.ofValue(path_value),
            Path(["test", "path", "empty"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "path", "empty"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.PATH)
        self.assertEqual([str(c) for c in sample.value.pathValue], [])

    async def test_path_values_with_special_chars(self) -> None:
        """Test path with special characters in components."""
        from soil.data import Path as DataPath
        path_value = Value(DataPath(["with space", "with/slash", "with.dot"]))
        request = self.storage.accept(
            SampleTree.ofValue(path_value),
            Path(["test", "path", "special"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "path", "special"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.PATH)
        self.assertEqual([str(c) for c in sample.value.pathValue], ["with space", "with/slash", "with.dot"])

    # -------------------------------------------------------------------------
    # List Encoding Tests (mirrors Swift: testListValues)
    # -------------------------------------------------------------------------

    async def test_list_values_mixed_types(self) -> None:
        """
        Test list with mixed types (mirrors Swift testListValues).

        Swift code:
        .list([
            .integer(123),
            .double(3.14),
            .string("abc"),
            .data(.init(repeating: 4, count: 42))
        ])
        """
        data_bytes = bytes([4] * 42)

        list_value = Value([
            Value(123),
            Value(3.14),
            Value("abc"),
            Value(data_bytes)
        ])

        request = self.storage.accept(
            SampleTree.ofValue(list_value),
            Path(["test", "list", "mixed"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "list", "mixed"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.LIST)

        items = sample.value.listValue
        self.assertIsNotNone(items)
        self.assertEqual(len(items), 4)
        self.assertEqual(items[0].type, ValueType.INTEGER)
        self.assertEqual(items[0].intValue, 123)
        self.assertEqual(items[1].type, ValueType.DOUBLE)
        self.assertAlmostEqual(items[1].doubleValue, 3.14, places=5)
        self.assertEqual(items[2].type, ValueType.STRING)
        self.assertEqual(items[2].stringValue, "abc")
        self.assertEqual(items[3].type, ValueType.DATA)
        self.assertEqual(items[3].dataValue, data_bytes)

    async def test_list_values_nested(self) -> None:
        """Test nested list: [[1, 2], [3, 4]]"""
        nested_list = Value([
            Value([Value(1), Value(2)]),
            Value([Value(3), Value(4)])
        ])

        request = self.storage.accept(
            SampleTree.ofValue(nested_list),
            Path(["test", "list", "nested"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "list", "nested"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.LIST)

        outer_items = sample.value.listValue
        self.assertIsNotNone(outer_items)
        self.assertEqual(len(outer_items), 2)

        # Check first inner list
        inner1 = outer_items[0].listValue
        self.assertIsNotNone(inner1)
        self.assertEqual(len(inner1), 2)
        self.assertEqual(inner1[0].intValue, 1)
        self.assertEqual(inner1[1].intValue, 2)

    async def test_list_values_empty(self) -> None:
        """Test empty list: []"""
        empty_list = Value([])

        request = self.storage.accept(
            SampleTree.ofValue(empty_list),
            Path(["test", "list", "empty"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "list", "empty"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.LIST)
        self.assertEqual(sample.value.listValue, [])

    # -------------------------------------------------------------------------
    # Map Encoding Tests (mirrors Swift: testMapValues)
    # -------------------------------------------------------------------------

    async def test_map_values_mixed_types(self) -> None:
        """
        Test map with mixed types (mirrors Swift testMapValues).

        Swift code:
        .map([
            "a": .integer(123),
            "b": .double(3.14),
            "c": .string("abc"),
            "d": .data(.init(repeating: 4, count: 42))
        ])
        """
        data_bytes = bytes([4] * 42)

        map_value = Value({
            "a": Value(123),
            "b": Value(3.14),
            "c": Value("abc"),
            "d": Value(data_bytes)
        })

        request = self.storage.accept(
            SampleTree.ofValue(map_value),
            Path(["test", "map", "mixed"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "map", "mixed"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.MAP)

        entries = sample.value.mapValue
        self.assertIsNotNone(entries)
        self.assertEqual(entries["a"].type, ValueType.INTEGER)
        self.assertEqual(entries["a"].intValue, 123)
        self.assertEqual(entries["b"].type, ValueType.DOUBLE)
        self.assertAlmostEqual(entries["b"].doubleValue, 3.14, places=5)
        self.assertEqual(entries["c"].type, ValueType.STRING)
        self.assertEqual(entries["c"].stringValue, "abc")
        self.assertEqual(entries["d"].type, ValueType.DATA)
        self.assertEqual(entries["d"].dataValue, data_bytes)

    async def test_map_values_nested(self) -> None:
        """Test nested map: {"outer": {"inner": 42}}"""
        nested_map = Value({
            "outer": Value({
                "inner": Value(42)
            })
        })

        request = self.storage.accept(
            SampleTree.ofValue(nested_map),
            Path(["test", "map", "nested"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "map", "nested"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.MAP)

        outer = sample.value.mapValue
        self.assertIsNotNone(outer)
        self.assertEqual(outer["outer"].type, ValueType.MAP)

        inner = outer["outer"].mapValue
        self.assertIsNotNone(inner)
        self.assertEqual(inner["inner"].type, ValueType.INTEGER)
        self.assertEqual(inner["inner"].intValue, 42)

    async def test_map_values_empty(self) -> None:
        """Test empty map: {}"""
        empty_map = Value({})

        request = self.storage.accept(
            SampleTree.ofValue(empty_map),
            Path(["test", "map", "empty"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "map", "empty"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.MAP)
        self.assertEqual(sample.value.mapValue, {})

    async def test_map_values_special_keys(self) -> None:
        """Test map with special keys (slash, dot, space)."""
        map_value = Value({
            "key/with/slash": Value(1),
            "key.with.dot": Value(2),
            "key with space": Value(3)
        })

        request = self.storage.accept(
            SampleTree.ofValue(map_value),
            Path(["test", "map", "special_keys"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "map", "special_keys"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.MAP)

        entries = sample.value.mapValue
        self.assertEqual(entries["key/with/slash"].intValue, 1)
        self.assertEqual(entries["key.with.dot"].intValue, 2)
        self.assertEqual(entries["key with space"].intValue, 3)

    # -------------------------------------------------------------------------
    # Basic Round-Trip Tests (mirrors Swift: saveAndGetSamples)
    # -------------------------------------------------------------------------

    async def test_roundtrip_integer(self) -> None:
        """Test integer round-trip."""
        request = self.storage.accept(
            SampleTree.ofValue(Value(123)),
            Path(["test", "roundtrip", "int"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "roundtrip", "int"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.INTEGER)
        self.assertEqual(sample.value.intValue, 123)

    async def test_roundtrip_double(self) -> None:
        """Test double round-trip."""
        request = self.storage.accept(
            SampleTree.ofValue(Value(3.14159)),
            Path(["test", "roundtrip", "double"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "roundtrip", "double"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.DOUBLE)
        self.assertAlmostEqual(sample.value.doubleValue, 3.14159, places=5)

    async def test_roundtrip_string(self) -> None:
        """Test string round-trip."""
        request = self.storage.accept(
            SampleTree.ofValue(Value("hello world")),
            Path(["test", "roundtrip", "string"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "roundtrip", "string"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.STRING)
        self.assertEqual(sample.value.stringValue, "hello world")

    async def test_roundtrip_null(self) -> None:
        """Test null round-trip."""
        request = self.storage.accept(
            SampleTree.ofValue(Value(None)),
            Path(["test", "roundtrip", "null"])
        )
        await request.wait()

        sample = await self.storage.currentSample(Path(["test", "roundtrip", "null"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.type, ValueType.NONE)

    # -------------------------------------------------------------------------
    # Tree Tests (mirrors Swift: getSubTree, subTreeWithDepth)
    # -------------------------------------------------------------------------

    async def test_get_subtree(self) -> None:
        """
        Test subtree retrieval (mirrors Swift getSubTree).

        Creates:
        a/
          b/
            c: 123
            d: 3.14
          e: "some"

        Then retrieves tree at "a" and verifies structure.
        """
        now = Timestamp.now()

        request = self.storage.accept(
            SampleTree.ofValue(Value(123), timestamp=now),
            Path(["a", "b", "c"])
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(3.14), timestamp=now),
            Path(["a", "b", "d"])
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value("some"), timestamp=now),
            Path(["a", "e"])
        )
        await request.wait()

        # Get full tree at "a"
        tree = await self.storage.tree(Path(["a"]))

        # Verify structure
        self.assertEqual(len(tree.samples), 0)
        self.assertEqual(len(tree.children), 2)  # b and e

        # Verify b
        self.assertIn("b", tree.children)
        b = tree.children["b"]
        self.assertEqual(len(b.samples), 0)
        self.assertEqual(len(b.children), 2)  # c and d

        # Verify c
        self.assertIn("c", b.children)
        c = b.children["c"]
        self.assertEqual(len(c.samples), 1)
        self.assertEqual(c.samples[0].value.intValue, 123)

        # Verify d
        self.assertIn("d", b.children)
        d = b.children["d"]
        self.assertEqual(len(d.samples), 1)
        self.assertAlmostEqual(d.samples[0].value.doubleValue, 3.14, places=5)

        # Verify e
        self.assertIn("e", tree.children)
        e = tree.children["e"]
        self.assertEqual(len(e.samples), 1)
        self.assertEqual(e.samples[0].value.stringValue, "some")

    async def test_subtree_with_depth_1(self) -> None:
        """Test subtree retrieval with depth=1."""
        now = Timestamp.now()

        request = self.storage.accept(
            SampleTree.ofValue(Value(123), timestamp=now),
            Path(["a", "b", "c"])
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(3.14), timestamp=now),
            Path(["a", "b", "d"])
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value("some"), timestamp=now),
            Path(["a", "e"])
        )
        await request.wait()

        # Get tree with depth=1
        tree = await self.storage.tree(Path(["a"]), depth=1)

        self.assertEqual(len(tree.samples), 0)
        self.assertEqual(len(tree.children), 2)  # b and e

        # b should have no children at depth=1
        self.assertIn("b", tree.children)
        b = tree.children["b"]
        self.assertEqual(len(b.children), 0)

        # e should have samples
        self.assertIn("e", tree.children)
        e = tree.children["e"]
        self.assertEqual(len(e.samples), 1)
        self.assertEqual(e.samples[0].value.stringValue, "some")

    async def test_subtree_with_depth_0(self) -> None:
        """Test subtree retrieval with depth=0."""
        now = Timestamp.now()

        request = self.storage.accept(
            SampleTree.ofValue(Value(123), timestamp=now),
            Path(["a", "b", "c"])
        )
        await request.wait()

        # Get tree with depth=0
        tree = await self.storage.tree(Path(["a"]), depth=0)

        self.assertEqual(len(tree.samples), 0)
        self.assertEqual(len(tree.children), 0)

    # -------------------------------------------------------------------------
    # Upsert Tests (mirrors Swift: testInsertDuplicate)
    # -------------------------------------------------------------------------

    async def test_upsert_same_timestamp(self) -> None:
        """
        Test upsert behavior (mirrors Swift testInsertDuplicate).

        Writing to the same path with the same timestamp should overwrite.
        """
        now = Timestamp.now()
        path = Path(["test", "upsert", "path"])

        # First write
        request = self.storage.accept(
            SampleTree.ofValue(Value(123), timestamp=now),
            path
        )
        await request.wait()

        # Verify first value
        samples = await self.storage.samples(path)
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0].value.intValue, 123)

        # Overwrite with same timestamp
        request = self.storage.accept(
            SampleTree.ofValue(Value(42), timestamp=now),
            path
        )
        await request.wait()

        # Should still have 1 sample with new value
        samples = await self.storage.samples(path)
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0].value.intValue, 42)

    # -------------------------------------------------------------------------
    # Current Sample Tests (mirrors Swift: testCurrentSample)
    # -------------------------------------------------------------------------

    async def test_current_sample_latest(self) -> None:
        """
        Test current_sample returns the latest sample (mirrors Swift testCurrentSample).

        current_sample should return the sample with the latest timestamp
        that is not in the future.
        """
        now = Timestamp.now()

        # Write samples in random order
        request = self.storage.accept(
            SampleTree.ofValue(Value(1), timestamp=now.adding(-5.0)),
            Path(["test", "current"])
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(3), timestamp=now.adding(-3.0)),
            Path(["test", "current"])
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(5), timestamp=now.adding(-1.0)),  # Latest
            Path(["test", "current"])
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(4), timestamp=now.adding(-2.0)),
            Path(["test", "current"])
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(2), timestamp=now.adding(-4.0)),
            Path(["test", "current"])
        )
        await request.wait()

        # current_sample should return the latest (value=5)
        sample = await self.storage.currentSample(Path(["test", "current"]))
        self.assertIsNotNone(sample)
        assert sample is not None
        self.assertEqual(sample.value.intValue, 5)

    # -------------------------------------------------------------------------
    # Time Range Tests (mirrors Swift: testSamplesInRange)
    # -------------------------------------------------------------------------

    async def test_samples_in_time_range(self) -> None:
        """
        Test time range query (mirrors Swift testSamplesInRange).
        """
        now = Timestamp.now()
        last_hour = now.adding(-3600.0)

        path = Path(["test", "time_range"])

        # Write samples in last hour
        request = self.storage.accept(
            SampleTree.ofValue(Value(1), timestamp=now.adding(-5.0)),
            path
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(3), timestamp=now.adding(-3.0)),
            path
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(5), timestamp=now.adding(-1.0)),
            path
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(4), timestamp=now.adding(-2.0)),
            path
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(2), timestamp=now.adding(-4.0)),
            path
        )
        await request.wait()

        # Write samples older than 1 hour
        request = self.storage.accept(
            SampleTree.ofValue(Value(11), timestamp=now.adding(-3605.0)),
            path
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(13), timestamp=now.adding(-3603.0)),
            path
        )
        await request.wait()
        request = self.storage.accept(
            SampleTree.ofValue(Value(15), timestamp=now.adding(-3601.0)),
            path
        )
        await request.wait()

        # Query last hour only
        samples = await self.storage.samples(path, start=last_hour, end=now)
        self.assertEqual(len(samples), 5)  # Only recent samples


# =============================================================================
# Swift JSON Format Tests
# =============================================================================

class TestSwiftJsonFormat(unittest.TestCase):
    """
    Tests that verify Python can read Swift's exact JSON format.

    Swift uses JSONEncoder with unkeyed container, producing:
    [typeId, value]

    These tests create Swift-format JSON directly and verify Python can decode it.
    """

    def test_decode_swift_integer(self) -> None:
        """Decode Swift format integer: [2, 42]"""
        enc = JsonEncoding()
        swift_json = json.dumps([2, 42]).encode('utf-8')
        decoded = enc.decode(swift_json)

        self.assertEqual(decoded.type, ValueType.INTEGER)
        self.assertEqual(decoded.intValue, 42)

    def test_decode_swift_double(self) -> None:
        """Decode Swift format double: [3, 3.14]"""
        enc = JsonEncoding()
        swift_json = json.dumps([3, 3.14]).encode('utf-8')
        decoded = enc.decode(swift_json)

        self.assertEqual(decoded.type, ValueType.DOUBLE)
        self.assertAlmostEqual(decoded.doubleValue, 3.14, places=5)

    def test_decode_swift_string(self) -> None:
        """Decode Swift format string: [4, "hello"]"""
        enc = JsonEncoding()
        swift_json = json.dumps([4, "hello"]).encode('utf-8')
        decoded = enc.decode(swift_json)

        self.assertEqual(decoded.type, ValueType.STRING)
        self.assertEqual(decoded.stringValue, "hello")

    def test_decode_swift_null(self) -> None:
        """Decode Swift format null: [0] (just type ID, no value)"""
        enc = JsonEncoding()
        # Swift encodes null as [0] - just the type ID, no second element
        swift_json = json.dumps([0]).encode('utf-8')
        decoded = enc.decode(swift_json)

        self.assertEqual(decoded.type, ValueType.NONE)

    def test_decode_swift_list(self) -> None:
        """Decode Swift format list: [6, [[2, 1], [3, 2.0]]]"""
        enc = JsonEncoding()
        swift_json = json.dumps([6, [[2, 1], [3, 2.0]]]).encode('utf-8')
        decoded = enc.decode(swift_json)

        self.assertEqual(decoded.type, ValueType.LIST)
        items = decoded.listValue
        self.assertIsNotNone(items)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].type, ValueType.INTEGER)
        self.assertEqual(items[0].intValue, 1)
        self.assertEqual(items[1].type, ValueType.DOUBLE)
        self.assertAlmostEqual(items[1].doubleValue, 2.0, places=5)

    def test_decode_swift_map(self) -> None:
        """Decode Swift format map: [7, {"a": [2, 42]}]"""
        enc = JsonEncoding()
        swift_json = json.dumps([7, {"a": [2, 42]}]).encode('utf-8')
        decoded = enc.decode(swift_json)

        self.assertEqual(decoded.type, ValueType.MAP)
        entries = decoded.mapValue
        self.assertIsNotNone(entries)
        self.assertEqual(entries["a"].type, ValueType.INTEGER)
        self.assertEqual(entries["a"].intValue, 42)

    def test_decode_swift_path(self) -> None:
        """Decode Swift format path: [5, ["a", "b", "c"]]"""
        enc = JsonEncoding()
        swift_json = json.dumps([5, ["a", "b", "c"]]).encode('utf-8')
        decoded = enc.decode(swift_json)

        self.assertEqual(decoded.type, ValueType.PATH)
        self.assertEqual(list(decoded.pathValue), ["a", "b", "c"])

    def test_decode_swift_nested_list(self) -> None:
        """Decode Swift format nested list: [6, [[6, [[2, 1], [2, 2]]]]]"""
        enc = JsonEncoding()
        swift_json = json.dumps([6, [[6, [[2, 1], [2, 2]]]]]).encode('utf-8')
        decoded = enc.decode(swift_json)

        self.assertEqual(decoded.type, ValueType.LIST)
        items = decoded.listValue
        self.assertIsNotNone(items)
        self.assertEqual(len(items), 1)

        inner_list = items[0].listValue
        self.assertIsNotNone(inner_list)
        self.assertEqual(len(inner_list), 2)
        self.assertEqual(inner_list[0].intValue, 1)
        self.assertEqual(inner_list[1].intValue, 2)

    def test_decode_swift_nested_map(self) -> None:
        """Decode Swift format nested map: [7, {"outer": {"_type": "map", "value": {"inner": [2, 42]}}}]"""
        enc = JsonEncoding()
        # Swift format for nested map: outer map contains inner map as a Value
        # [7, {"outer": [7, {"inner": [2, 42]]}]]
        # Build Swift format step by step to ensure correct structure
        inner_most = [2, 42]  # integer 42
        inner_map = [7, {"inner": inner_most}]  # map with 'inner' key
        outer_map = [7, {"outer": inner_map}]  # map with 'outer' key
        swift_json = json.dumps(outer_map).encode('utf-8')
        decoded = enc.decode(swift_json)

        self.assertEqual(decoded.type, ValueType.MAP)
        entries = decoded.mapValue
        self.assertIsNotNone(entries)

        outer = entries["outer"]
        self.assertEqual(outer.type, ValueType.MAP)
        inner_map = outer.mapValue
        self.assertIsNotNone(inner_map)
        self.assertEqual(inner_map["inner"].type, ValueType.INTEGER)
        self.assertEqual(inner_map["inner"].intValue, 42)


# =============================================================================
# Helper Functions
# =============================================================================

def repeating(value: int, count: int) -> list[int]:
    """Helper to create repeated byte values (mirrors Swift .init(repeating:count:))."""
    return [value] * count


if __name__ == "__main__":
    unittest.main()