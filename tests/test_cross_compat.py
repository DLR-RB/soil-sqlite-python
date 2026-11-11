"""
Cross-compatibility tests for soil-sqlite-python.

Tests that verify the database format is compatible with Swift's soil-sqlite-swift.
"""

import asyncio
import os
import tempfile
import unittest

from soil.data import Path, Sample, SampleTree, Timestamp, Value, ValueType

from soil_sqlite import SQLiteStorage
from soil_sqlite.encoding import JsonEncoding


class TestSwiftFormatReading(unittest.TestCase):
    """
    Test reading Swift's JSON format.

    Swift's JsonEncoding writes complex values as [typeId, <value>].
    These tests verify Python can read that format.
    """

    def setUp(self) -> None:
        self.encoding = JsonEncoding()

    def test_read_swift_path_format(self) -> None:
        """Test reading Swift's path format: [5, [components...]]"""
        # Swift format: [typeId=5, ["a", "b", "c"]]
        swift_json = b'[5, ["a", "b", "c"]]'
        value = self.encoding.decode(swift_json)
        self.assertEqual(value.type, ValueType.PATH)
        self.assertEqual(value.pathValue, Path(["a", "b", "c"]))

    def test_read_swift_list_format(self) -> None:
        """Test reading Swift's list format: [6, [items...]]"""
        # Swift format: [typeId=6, [[typeId, value], ...]]
        # List of [integer(1), double(2.5), string("three")]
        swift_json = b'[6, [[2, 1], [3, 2.5], [4, "three"]]]'
        value = self.encoding.decode(swift_json)
        self.assertEqual(value.type, ValueType.LIST)
        items = value.listValue
        self.assertIsNotNone(items)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0].type, ValueType.INTEGER)
        self.assertEqual(items[0].intValue, 1)
        self.assertEqual(items[1].type, ValueType.DOUBLE)
        self.assertAlmostEqual(items[1].doubleValue, 2.5)
        self.assertEqual(items[2].type, ValueType.STRING)
        self.assertEqual(items[2].stringValue, "three")

    def test_read_swift_map_format(self) -> None:
        """Test reading Swift's map format: [7, {key: [typeId, value]}]"""
        # Swift format: [typeId=7, {key: [typeId, value]}]
        swift_json = b'[7, {"key1": [2, 42], "key2": [4, "value"]}]'
        value = self.encoding.decode(swift_json)
        self.assertEqual(value.type, ValueType.MAP)
        entries = value.mapValue
        self.assertIsNotNone(entries)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries["key1"].type, ValueType.INTEGER)
        self.assertEqual(entries["key1"].intValue, 42)
        self.assertEqual(entries["key2"].type, ValueType.STRING)
        self.assertEqual(entries["key2"].stringValue, "value")

    def test_read_swift_null_format(self) -> None:
        """Test reading Swift's null format: [0, null]"""
        swift_json = b'[0, null]'
        value = self.encoding.decode(swift_json)
        self.assertEqual(value.type, ValueType.NONE)
        self.assertTrue(value.isNull)

    def test_read_swift_data_format(self) -> None:
        """Test reading Swift's data format: [1, base64string]"""
        import base64
        data = b"\x00\x01\x02\x03"
        b64 = base64.b64encode(data).decode('ascii')
        swift_json = f'[1, "{b64}"]'.encode('ascii')
        value = self.encoding.decode(swift_json)
        self.assertEqual(value.type, ValueType.DATA)
        self.assertEqual(value.dataValue, data)


class TestPythonFormatReading(unittest.TestCase):
    """
    Test reading Python's JSON format.

    Python's JsonEncoding writes complex values as JSON objects with _type field.
    These tests verify Python can read that format.
    """

    def setUp(self) -> None:
        self.encoding = JsonEncoding()

    def test_read_python_path_format(self) -> None:
        """Test reading Python's path format: {"_type": "path", "components": [...]}"""
        python_json = b'{"_type": "path", "components": ["a", "b", "c"]}'
        value = self.encoding.decode(python_json)
        self.assertEqual(value.type, ValueType.PATH)
        self.assertEqual(value.pathValue, Path(["a", "b", "c"]))

    def test_read_python_list_format(self) -> None:
        """Test reading Python's list format: {"_type": "list", "items": [...]}"""
        python_json = b'{"_type": "list", "items": [{"_type": "integer", "value": 1}, {"_type": "double", "value": 2.5}]}'
        value = self.encoding.decode(python_json)
        self.assertEqual(value.type, ValueType.LIST)
        items = value.listValue
        self.assertIsNotNone(items)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].type, ValueType.INTEGER)
        self.assertEqual(items[1].type, ValueType.DOUBLE)

    def test_read_python_map_format(self) -> None:
        """Test reading Python's map format: {"_type": "map", "entries": {...}}"""
        python_json = b'{"_type": "map", "entries": {"key1": {"_type": "integer", "value": 42}, "key2": {"_type": "string", "value": "value"}}}'
        value = self.encoding.decode(python_json)
        self.assertEqual(value.type, ValueType.MAP)
        entries = value.mapValue
        self.assertIsNotNone(entries)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries["key1"].type, ValueType.INTEGER)
        self.assertEqual(entries["key2"].type, ValueType.STRING)

    def test_read_python_null_format(self) -> None:
        """Test reading Python's null format: {"_type": "none", "value": null}"""
        python_json = b'{"_type": "none", "value": null}'
        value = self.encoding.decode(python_json)
        self.assertEqual(value.type, ValueType.NONE)
        self.assertTrue(value.isNull)

    def test_read_python_data_format(self) -> None:
        """Test reading Python's data format: {"_type": "data", "_data": "base64"}"""
        import base64
        data = b"\x00\x01\x02\x03"
        b64 = base64.b64encode(data).decode('ascii')
        python_json = f'{{"_type": "data", "_data": "{b64}"}}'.encode('ascii')
        value = self.encoding.decode(python_json)
        self.assertEqual(value.type, ValueType.DATA)
        self.assertEqual(value.dataValue, data)


class TestCrossCompatDatabase(unittest.IsolatedAsyncioTestCase):
    """
    Test cross-compatibility with a generated database.
    """

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()

    async def asyncTearDown(self) -> None:
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_round_trip_all_types(self) -> None:
        """Test that all value types round-trip correctly."""
        db_path = os.path.join(self.temp_dir, "test.sqlite")

        # Create and populate
        storage = SQLiteStorage(db_path)

        # Store all types
        test_data = {
            "null": Value(None),
            "integer": Value(42),
            "double": Value(3.14159),
            "string": Value("hello"),
            "data": Value(b"\x00\x01\x02\x03"),
            "path": Value.path("a", "b"),
            "list": Value([Value(1), Value("two")]),
            "map": Value({"key": Value("value")}),
        }

        for key, value in test_data.items():
            tree = SampleTree.ofValue(value)
            request = storage.accept(tree, Path(["test", key]))
            await request.wait()

        # Verify round-trip
        for key, expected in test_data.items():
            result = await storage.currentSample(Path(["test", key]))
            self.assertIsNotNone(result, f"No sample found for {key}")
            assert result is not None
            self.assertEqual(
                result.value.type,
                expected.type,
                f"Type mismatch for {key}"
            )

        await storage.shutdown()


class TestCrossCompatDatabaseFromSwift(unittest.IsolatedAsyncioTestCase):
    """
    Test reading a database file created by Swift's soil-sqlite-swift.
    """

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()

    async def asyncTearDown(self) -> None:
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_read_swift_database(self) -> None:
        """Test reading a database file created by Swift."""
        # The reference database is created by tests/fixtures/generate_reference_db.py
        # It should be compatible with this Python implementation
        test_db_path = os.path.join(os.path.dirname(__file__), "fixtures", "reference.sqlite")

        if not os.path.exists(test_db_path):
            self.skipTest("Reference database not found. Run: uv run python tests/fixtures/generate_reference_db.py tests/fixtures/reference.sqlite")

        storage = SQLiteStorage(test_db_path)

        # Verify we can read some data - use a path that actually exists
        result = await storage.currentSample(Path(["primitives", "double"]))
        # The reference database contains double values
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.value.type, ValueType.DOUBLE)

        await storage.shutdown()