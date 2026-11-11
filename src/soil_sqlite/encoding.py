"""
Encoding for complex values in soil-sqlite-python.

Supports dual-format reading:
- Python format: {"_type": "...", ...} for values written by Python
- Swift format: [typeId, <value>] for values written by Swift's JsonEncoding

This allows Python to read databases created by Swift (with JsonEncoding default).
"""

from __future__ import annotations

import json
from typing import Any, Protocol

from soil.data import Path, Value, ValueType


class BlobEncoding(Protocol):
    """Protocol for encoding/decoding complex values to/from blobs."""

    def encode(self, value: Value) -> bytes:
        """Encode a complex value to bytes."""
        ...

    def decode(self, data: bytes) -> Value:
        """Decode bytes to a complex value."""
        ...


class JsonEncoding:
    """
    JSON encoding for complex values.

    Uses a Python-native format that is distinct from Swift's JSON encoding,
    but can read both formats for cross-compatibility.

    Python write format:
    - path: {"_type": "path", "components": [...]}
    - list: {"_type": "list", "items": [...]}
    - map: {"_type": "map", "entries": {...}}

    Python read format (dual-format support):
    - Detects Python format by {"_type": ...} key
    - Detects Swift format by [typeId, ...] array
    """

    def encode(self, value: Value) -> bytes:
        """
        Encode a complex value to JSON bytes.

        Parameters
        ----------
        value : Value
            The value to encode (must be path, list, or map).

        Returns
        -------
        bytes
            JSON-encoded bytes.
        """
        obj = self._to_json_object(value)
        return json.dumps(obj, ensure_ascii=False).encode("utf-8")

    def _to_json_object(self, value: Value) -> dict[str, Any]:
        """Convert a Value to a JSON-serializable object."""
        if value.type == ValueType.PATH:
            path = value.pathValue
            assert path is not None
            return {"_type": "path", "components": list(path)}

        elif value.type == ValueType.LIST:
            items = value.listValue
            assert items is not None
            return {
                "_type": "list",
                "items": [self._to_json_value(item) for item in items]
            }

        elif value.type == ValueType.MAP:
            entries = value.mapValue
            assert entries is not None
            return {
                "_type": "map",
                "entries": {k: self._to_json_value(v) for k, v in entries.items()}
            }

        else:
            raise ValueError(f"Cannot encode {value.type} as JSON")

    def _to_json_value(self, value: Any) -> Any:
        """Convert a Value (or primitive) to a JSON-serializable primitive or nested structure."""
        # Handle primitive values (not wrapped in Value)
        if value is None:
            return None
        elif isinstance(value, bool):
            # bool is subclass of int, check first
            return int(value)
        elif isinstance(value, int):
            return value
        elif isinstance(value, float):
            return value
        elif isinstance(value, str):
            return value
        elif isinstance(value, bytes):
            import base64
            return {"_data": base64.b64encode(value).decode("ascii")}
        elif isinstance(value, list):
            # Handle nested list of primitives or Values
            return [self._to_json_value(item) for item in value]
        elif isinstance(value, dict):
            # Handle nested dict with primitives or Values as values
            return {k: self._to_json_value(v) for k, v in value.items()}

        # Handle Value objects
        if not isinstance(value, Value):
            raise ValueError(f"Expected Value or primitive, got {type(value)}")

        if value.type == ValueType.NONE:
            return None
        elif value.type == ValueType.INTEGER:
            return value.intValue
        elif value.type == ValueType.DOUBLE:
            return value.doubleValue
        elif value.type == ValueType.STRING:
            return value.stringValue
        elif value.type == ValueType.DATA:
            # bytes as base64
            import base64
            data = value.dataValue
            assert data is not None
            return {"_data": base64.b64encode(data).decode("ascii")}
        elif value.type == ValueType.PATH:
            return self._to_json_object(value)
        elif value.type == ValueType.LIST:
            return self._to_json_object(value)
        elif value.type == ValueType.MAP:
            return self._to_json_object(value)
        else:
            raise ValueError(f"Cannot encode {value.type} as JSON")

    def decode(self, data: bytes) -> Value:
        """
        Decode JSON bytes to a complex value.

        Supports both Python format ({"_type": ...}) and Swift format ([typeId, ...]).

        Parameters
        ----------
        data : bytes
            JSON-encoded bytes.

        Returns
        -------
        Value
            The decoded value.

        Raises
        ------
        ValueError
            If the data cannot be decoded.
        """
        obj = json.loads(data.decode("utf-8"))
        return self._from_json(obj)

    def _from_json(self, obj: Any) -> Value:
        """Convert a JSON object to a Value, detecting format."""
        # Detect format: Python uses dict with "_type", Swift uses list [typeId, ...]
        if isinstance(obj, list):
            # Swift format: [typeId, <value>]
            return self._from_swift_format(obj)
        elif isinstance(obj, dict):
            # Python format: {"_type": "...", ...}
            return self._from_python_format(obj)
        else:
            raise ValueError(f"Unexpected JSON root type: {type(obj)}")

    def _from_python_format(self, obj: dict[str, Any]) -> Value:
        """Decode Python JSON format."""
        value_type = obj.get("_type")

        if value_type == "path":
            components = obj.get("components", [])
            return Value(Path(components))

        elif value_type == "list":
            items = obj.get("items", [])
            return Value([self._from_json_value(item) for item in items])

        elif value_type == "map":
            entries = obj.get("entries", {})
            return Value({k: self._from_json_value(v) for k, v in entries.items()})

        elif value_type == "data":
            # Handle {"_data": "base64..."}
            if "_data" in obj:
                import base64
                return Value(base64.b64decode(obj["_data"]))
            raise ValueError(f"Invalid data format: {obj}")

        elif value_type == "integer":
            return Value(obj.get("value", 0))

        elif value_type == "double":
            return Value(obj.get("value", 0.0))

        elif value_type == "string":
            return Value(obj.get("value", ""))

        elif value_type == "none":
            return Value(None)

        else:
            raise ValueError(f"Unknown Python value type: {value_type}")

    def _from_json_value(self, obj: Any) -> Value:
        """Convert a JSON value to a Value."""
        if obj is None:
            return Value(None)
        elif isinstance(obj, bool):
            # bool is subclass of int in Python, check first
            return Value(int(obj))
        elif isinstance(obj, int):
            return Value(obj)
        elif isinstance(obj, float):
            return Value(obj)
        elif isinstance(obj, str):
            return Value(obj)
        elif isinstance(obj, list):
            # Check if this is a Swift-format value [typeId, <value>]
            if self._is_swift_format_value(obj):
                return self._from_swift_format(obj)
            return Value([self._from_json_value(item) for item in obj])
        elif isinstance(obj, dict):
            # Check if this is a Python-format value {"_type": "...", ...}
            if "_type" in obj:
                return self._from_python_format(obj)
            # Could be nested value or data wrapper
            if "_data" in obj and len(obj) == 1:
                import base64
                return Value(base64.b64decode(obj["_data"]))
            return Value({k: self._from_json_value(v) for k, v in obj.items()})
        else:
            raise ValueError(f"Cannot decode JSON value: {obj!r}")

    def _is_swift_format_value(self, obj: Any) -> bool:
        """
        Check if a list is a Swift-format value [typeId, <value>].

        Swift format: first element is type ID (0-7), second is the value.
        """
        if not isinstance(obj, list) or len(obj) < 2:
            return False
        type_id = obj[0]
        # Valid type IDs are 0-7
        if not isinstance(type_id, int) or type_id < 0 or type_id > 7:
            return False
        return True

    def _from_swift_format(self, arr: list[Any]) -> Value:
        """
        Decode Swift JSON format: [typeId, <value>].

        Type IDs match Swift's ValueType.columnId:
        0=null, 1=data, 2=integer, 3=double, 4=string, 5=path, 6=list, 7=map

        Note: null is encoded as just [0] without a value element.
        """
        if len(arr) < 1:
            raise ValueError(f"Invalid Swift format (need at least type ID): {arr}")

        type_id = arr[0]

        # Null is special: encoded as [0] without a value element
        if type_id == 0:
            return Value(None)

        # All other types need a value element
        if len(arr) < 2:
            raise ValueError(f"Invalid Swift format (need value for type {type_id}): {arr}")

        raw_value = arr[1]

        # Map Swift type IDs to Python handling
        if type_id == 0:  # null
            return Value(None)
        elif type_id == 1:  # data
            # Swift encodes Data as base64 string in JSON
            import base64
            return Value(base64.b64decode(raw_value))
        elif type_id == 2:  # integer
            return Value(int(raw_value))
        elif type_id == 3:  # double
            return Value(float(raw_value))
        elif type_id == 4:  # string
            return Value(str(raw_value))
        elif type_id == 5:  # path
            # Swift encodes Path as [component1, component2, ...]
            if not isinstance(raw_value, list):
                raise ValueError(f"Path value must be array: {raw_value}")
            return Value(Path(raw_value))
        elif type_id == 6:  # list
            if not isinstance(raw_value, list):
                raise ValueError(f"List value must be array: {raw_value}")
            return Value([self._from_swift_value(item) for item in raw_value])
        elif type_id == 7:  # map
            if not isinstance(raw_value, dict):
                raise ValueError(f"Map value must be object: {raw_value}")
            return Value({k: self._from_swift_value(v) for k, v in raw_value.items()})
        else:
            raise ValueError(f"Unknown Swift type ID: {type_id}")

    def _from_swift_value(self, obj: Any) -> Value:
        """Decode a nested Swift-format value."""
        if isinstance(obj, list) and len(obj) >= 2 and isinstance(obj[0], int):
            # Nested complex value
            return self._from_swift_format(obj)
        elif obj is None:
            return Value(None)
        elif isinstance(obj, bool):
            return Value(int(obj))
        elif isinstance(obj, int):
            return Value(obj)
        elif isinstance(obj, float):
            return Value(obj)
        elif isinstance(obj, str):
            return Value(obj)
        elif isinstance(obj, list):
            return Value([self._from_swift_value(item) for item in obj])
        elif isinstance(obj, dict):
            return Value({k: self._from_swift_value(v) for k, v in obj.items()})
        else:
            raise ValueError(f"Cannot decode Swift value: {obj!r}")
