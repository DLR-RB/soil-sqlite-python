#!/usr/bin/env python3
"""
Generate a reference SQLite database for cross-compatibility testing.

This script creates a database with comprehensive test data covering:
- All value types (null, integer, double, string, data, path, list, map)
- Edge cases (empty strings, unicode, large values, special characters)
- Multi-sample scenarios (time series, duplicates)
- Path hierarchy tests

The generated database can be used to test:
- Python reading its own writes (schema/format verification)
- Swift reading Python-generated databases (pending Swift test updates)
"""

import os
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from soil.data import Path, Sample, SampleTree, Timestamp, Value
from soil_sqlite import SQLiteStorage


def generate_reference_database(output_path: str) -> None:
    """
    Generate a comprehensive reference database.

    Parameters
    ----------
    output_path : str
        Path where the database will be saved.
    """
    print(f"Generating reference database at {output_path}...")

    storage = SQLiteStorage(output_path)

    try:
        # === Primitive Types ===
        print("  Writing primitive types...")

        # Null values
        null_samples = [
            Sample(Value(None), Timestamp.fromTimeIntervalSince1970(1.0)),
            Sample(Value(None), Timestamp.fromTimeIntervalSince1970(2.0)),
            Sample(Value(None), Timestamp.fromTimeIntervalSince1970(3.0)),
        ]
        storage.accept(SampleTree(null_samples), Path("primitives", "null"))

        # Integer values (edge cases)
        int_values = [0, -1, 1, 42, 2147483647, -2147483648, 9223372036854775807, -9223372036854775808]
        int_samples = [Sample(Value.integer(v), Timestamp.fromTimeIntervalSince1970(float(i + 1))) for i, v in enumerate(int_values)]
        storage.accept(SampleTree(int_samples), Path("primitives", "integer"))

        # Double values (edge cases)
        double_values = [0.0, -1.5, 3.14159265358979, 1e-10, 1e+10, float('inf'), float('-inf')]
        double_samples = [Sample(Value.double(v), Timestamp.fromTimeIntervalSince1970(float(i + 1))) for i, v in enumerate(double_values)]
        storage.accept(SampleTree(double_samples), Path("primitives", "double"))

        # String values (edge cases)
        string_samples = [
            Sample(Value.string(""), Timestamp.fromTimeIntervalSince1970(1.0)),
            Sample(Value.string("hello"), Timestamp.fromTimeIntervalSince1970(2.0)),
            Sample(Value.string("with\nnewline"), Timestamp.fromTimeIntervalSince1970(3.0)),
            Sample(Value.string("with\ttab"), Timestamp.fromTimeIntervalSince1970(4.0)),
            Sample(Value.string("unicode: 你好世界 🌍"), Timestamp.fromTimeIntervalSince1970(5.0)),
            Sample(Value.string("a" * 1000), Timestamp.fromTimeIntervalSince1970(6.0)),
        ]
        storage.accept(SampleTree(string_samples), Path("primitives", "string"))

        # Data values (edge cases)
        data_samples = [
            Sample(Value.data(b""), Timestamp.fromTimeIntervalSince1970(1.0)),
            Sample(Value.data(b"\x00"), Timestamp.fromTimeIntervalSince1970(2.0)),
            Sample(Value.data(b"\x00\x01\x02\x03"), Timestamp.fromTimeIntervalSince1970(3.0)),
            Sample(Value.data(os.urandom(1000)), Timestamp.fromTimeIntervalSince1970(4.0)),
        ]
        storage.accept(SampleTree(data_samples), Path("primitives", "data"))

        # === Complex Types ===
        print("  Writing complex types...")

        # Path values
        path_samples = [
            Sample(Value.path(), Timestamp.fromTimeIntervalSince1970(1.0)),
            Sample(Value.path("single"), Timestamp.fromTimeIntervalSince1970(2.0)),
            Sample(Value.path("a", "b", "c"), Timestamp.fromTimeIntervalSince1970(3.0)),
            Sample(Value.path("with space", "special/char"), Timestamp.fromTimeIntervalSince1970(4.0)),
        ]
        storage.accept(SampleTree(path_samples), Path("complex", "path"))

        # List values
        list_samples = [
            Sample(Value([]), Timestamp.fromTimeIntervalSince1970(1.0)),
            Sample(Value([Value.integer(1)]), Timestamp.fromTimeIntervalSince1970(2.0)),
            Sample(Value([Value.integer(1), Value.double(2.0), Value.string("three")]), Timestamp.fromTimeIntervalSince1970(3.0)),
            Sample(Value([Value([Value.integer(i)]) for i in range(100)]), Timestamp.fromTimeIntervalSince1970(4.0)),
        ]
        storage.accept(SampleTree(list_samples), Path("complex", "list"))

        # Map values
        map_samples = [
            Sample(Value({}), Timestamp.fromTimeIntervalSince1970(1.0)),
            Sample(Value({"k": Value.string("v")}), Timestamp.fromTimeIntervalSince1970(2.0)),
            Sample(Value({"nested": Value({"map": Value.string("value")})}), Timestamp.fromTimeIntervalSince1970(3.0)),
            Sample(Value({f"key{i}": Value.integer(i) for i in range(50)}), Timestamp.fromTimeIntervalSince1970(4.0)),
        ]
        storage.accept(SampleTree(map_samples), Path("complex", "map"))

        # Nested complex types
        nested_value = Value({
            "list": Value([Value.integer(1), Value.integer(2)]),
            "map": Value({"a": Value.string("b")})
        })
        nested_list = Value([
            Value({"x": Value.integer(1)}),
            Value({"y": Value.integer(2)})
        ])
        complex_samples = [
            Sample(nested_value, Timestamp.fromTimeIntervalSince1970(1.0)),
            Sample(nested_list, Timestamp.fromTimeIntervalSince1970(2.0)),
        ]
        storage.accept(SampleTree(complex_samples), Path("complex", "nested"))

        # === Edge Cases ===
        print("  Writing edge cases...")

        # Empty string key in map
        edge_map = Value({"": Value.string("empty key")})
        storage.accept(SampleTree.of_value(edge_map), Path("edge", "empty_string_key"))

        # Special characters in keys
        special_map = Value({
            "key/with/slash": Value.integer(1),
            "key.with.dot": Value.integer(2)
        })
        storage.accept(SampleTree.of_value(special_map), Path("edge", "special_chars"))

        # Unicode keys
        unicode_map = Value({
            "日本語": Value.integer(1),
            "émojis🎉": Value.integer(2)
        })
        storage.accept(SampleTree.of_value(unicode_map), Path("edge", "unicode_keys"))

        # Large values
        large_string = "x" * 100000  # 100KB string
        storage.accept(SampleTree.of_value(Value.string(large_string)), Path("edge", "large_string"))

        large_list = Value([Value.integer(i) for i in range(1000)])
        storage.accept(SampleTree.of_value(large_list), Path("edge", "large_list"))

        # === Multi-Sample Tests ===
        print("  Writing multi-sample tests...")

        # Time series ascending
        ascending_samples = [
            Sample(Value.integer(i), Timestamp.fromTimeIntervalSince1970(float(i)))
            for i in range(1, 101)
        ]
        storage.accept(SampleTree(ascending_samples), Path("timeseries", "ascending"))

        # Time series descending
        descending_samples = [
            Sample(Value.integer(i), Timestamp.fromTimeIntervalSince1970(float(101 - i)))
            for i in range(1, 101)
        ]
        storage.accept(SampleTree(descending_samples), Path("timeseries", "descending"))

        # Duplicates (same timestamp - tests upsert)
        dup_ts = Timestamp.fromTimeIntervalSince1970(1000.0)
        dup_samples = [
            Sample(Value.integer(i), dup_ts)
            for i in range(1, 11)
        ]
        storage.accept(SampleTree(dup_samples), Path("timeseries", "duplicates"))

        # === Path Hierarchy Tests ===
        print("  Writing path hierarchy...")

        # Deep hierarchy
        leaf = SampleTree.of_value(Value.integer(1), Path("level3_a"))
        level2_a = SampleTree(children={"level3_a": leaf})
        level2_b = SampleTree.of_value(Value.integer(2))
        level1_a = SampleTree(children={"level2_a": level2_a, "level2_b": level2_b})
        level1_b = SampleTree.of_value(Value.integer(3))
        level1_c = SampleTree.of_value(Value.integer(4))
        root = SampleTree(children={
            "level1_a": level1_a,
            "level1_b": level1_b,
            "level1_c": level1_c
        })
        storage.accept(root, Path("root"))

        # Tree with samples at multiple levels
        multi_level = SampleTree(
            samples=[Sample(Value.string("root level"), Timestamp.fromTimeIntervalSince1970(1.0))],
            children={
                "child1": SampleTree(
                    samples=[Sample(Value.integer(1), Timestamp.fromTimeIntervalSince1970(2.0))],
                    children={
                        "grandchild": SampleTree.of_value(Value.boolean(True) if hasattr(Value, 'boolean') else Value.integer(99))
                    }
                )
            }
        )
        storage.accept(multi_level, Path("multi_level"))

        print("Reference database generated successfully!")

    finally:
        storage.close()


if __name__ == "__main__":
    output = sys.argv[1] if len(sys.argv) > 1 else "reference.sqlite"
    generate_reference_database(output)
