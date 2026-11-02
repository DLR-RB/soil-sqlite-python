"""
Cross-compatibility tests for soil-sqlite-python.

Tests that verify the database format is compatible with Swift's soil-sqlite-swift.
"""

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

    def test_read_swift_nested_list(self) -> None:
        """Test reading nested Swift list format."""
        # [6, [[6, [[2, 1], [2, 2]]], [6, [[2, 3], [2, 4]]]]]
        # Outer list containing two inner lists
        swift_json = b'[6, [[6, [[2, 1], [2, 2]]], [6, [[2, 3], [2, 4]]]]]'
        value = self.encoding.decode(swift_json)
        self.assertEqual(value.type, ValueType.LIST)
        items = value.listValue
        self.assertIsNotNone(items)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].type, ValueType.LIST)

    def test_read_swift_nested_map(self) -> None:
        """Test reading nested Swift map format."""
        swift_json = b'[7, {"outer": [7, {"inner": [4, "value"]}]}]'
        value = self.encoding.decode(swift_json)
        self.assertEqual(value.type, ValueType.MAP)
        outer = value.mapValue
        self.assertIsNotNone(outer)
        self.assertIn("outer", outer)
        self.assertEqual(outer["outer"].type, ValueType.MAP)
        inner = outer["outer"].mapValue
        self.assertIsNotNone(inner)
        self.assertEqual(inner["inner"].stringValue, "value")


class TestPythonFormatReading(unittest.TestCase):
    """
    Test reading Python's JSON format.

    Python writes complex values as {"_type": "...", ...}.
    """

    def setUp(self) -> None:
        self.encoding = JsonEncoding()

    def test_read_python_path_format(self) -> None:
        """Test reading Python's path format."""
        python_json = b'{"_type": "path", "components": ["a", "b", "c"]}'
        value = self.encoding.decode(python_json)
        self.assertEqual(value.type, ValueType.PATH)
        self.assertEqual(value.pathValue, Path(["a", "b", "c"]))

    def test_read_python_list_format(self) -> None:
        """Test reading Python's list format."""
        python_json = b'{"_type": "list", "items": [[2, 1], [4, "hello"]]}'
        value = self.encoding.decode(python_json)
        self.assertEqual(value.type, ValueType.LIST)
        items = value.listValue
        self.assertIsNotNone(items)
        self.assertEqual(len(items), 2)

    def test_read_python_map_format(self) -> None:
        """Test reading Python's map format."""
        python_json = b'{"_type": "map", "entries": {"key": [2, 42]}}'
        value = self.encoding.decode(python_json)
        self.assertEqual(value.type, ValueType.MAP)
        entries = value.mapValue
        self.assertIsNotNone(entries)
        self.assertEqual(entries["key"].type, ValueType.INTEGER)
        self.assertEqual(entries["key"].intValue, 42)

    def test_read_python_data_format(self) -> None:
        """Test reading Python's data format."""
        import base64
        data = b"\x00\x01\x02\x03"
        b64 = base64.b64encode(data).decode('ascii')
        python_json = f'{{"_type": "data", "_data": "{b64}"}}'.encode('ascii')
        value = self.encoding.decode(python_json)
        self.assertEqual(value.type, ValueType.DATA)
        self.assertEqual(value.dataValue, data)


class TestCrossCompatDatabase(unittest.TestCase):
    """
    Test cross-compatibility with a generated database.
    """

    def test_round_trip_all_types(self) -> None:
        """Test that all value types round-trip correctly."""
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")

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
                storage.accept(tree, Path(["test", key]))

            # Verify round-trip
            for key, expected in test_data.items():
                result = storage.current_sample(Path(["test", key]))
                self.assertIsNotNone(result, f"No sample found for {key}")
                assert result is not None
                self.assertEqual(
                    result.value.type,
                    expected.type,
                    f"Type mismatch for {key}"
                )

            storage.close()


if __name__ == "__main__":
    unittest.main()
