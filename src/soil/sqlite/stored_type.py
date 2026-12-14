"""
The type codes of the `type` column of the `values` table, and the conversion of values.
"""

from __future__ import annotations

import math
from enum import IntEnum
from typing import Any, Protocol

from soil.data import Value, ValueType

from .error import InvalidValueError
from .file_types import FileValueTypes


class ValueEncoding(Protocol):
    """
    The encoding of paths, lists and maps.

    The storage only uses the content functions, since the value type is stored in a separate column.
    The encodings of `soil.encoding` (`BinaryEncoding`, `JsonEncoding`, `CompactJsonEncoding`) conform to this protocol.
    """

    def encodeValueContent(self, value: Value) -> bytes: ...

    def decodeValueContent(self, data: bytes, valueType: ValueType) -> Value: ...


class StoredType(IntEnum):
    """
    The type codes stored in the `type` column of the `values` table.

    The type is needed to distinguish values sharing an SQLite storage class
    (e.g. data and lists are both stored as `BLOB`), and to restore `NaN`, which SQLite stores as `NULL`.

    Values stored in files (by `SQLiteFileStorage`) use the code of their type plus `FILE_OFFSET`,
    and store the name of the file as `TEXT` (e.g. `104` for data in a file).

    Warning: The raw values are persisted in the database, so they must never change.
    """

    NONE = 0
    INTEGER = 1
    DOUBLE = 2
    STRING = 3
    DATA = 4
    PATH = 5
    LIST = 6
    MAP = 7

    @property
    def fileCode(self) -> int:
        """ The type code of a value of this type stored in a file """
        return int(self) + FILE_OFFSET

    @property
    def valueType(self) -> ValueType:
        """ The SOIL value type corresponding to the stored type """
        return _VALUE_TYPES[self]

    @property
    def fileOption(self) -> FileValueTypes:
        """ The file option of the type, or an empty set for types which are never stored in files """
        return _FILE_OPTIONS.get(self, FileValueTypes(0))

    @staticmethod
    def of(value: Value) -> StoredType:
        """ Get the stored type of a value """
        return _STORED_TYPES[value.type]


FILE_OFFSET = 100
""" The offset added to the type code of values stored in files """

_VALUE_TYPES = {
    StoredType.NONE: ValueType.NONE,
    StoredType.INTEGER: ValueType.INTEGER,
    StoredType.DOUBLE: ValueType.DOUBLE,
    StoredType.STRING: ValueType.STRING,
    StoredType.DATA: ValueType.DATA,
    StoredType.PATH: ValueType.PATH,
    StoredType.LIST: ValueType.LIST,
    StoredType.MAP: ValueType.MAP,
}

_STORED_TYPES = {valueType: stored for stored, valueType in _VALUE_TYPES.items()}

_FILE_OPTIONS = {
    StoredType.STRING: FileValueTypes.STRING,
    StoredType.DATA: FileValueTypes.DATA,
    StoredType.PATH: FileValueTypes.PATH,
    StoredType.LIST: FileValueTypes.LIST,
    StoredType.MAP: FileValueTypes.MAP,
}


def bindableValue(value: Value, encoding: ValueEncoding) -> Any:
    """
    Convert a value to the native SQLite type where possible.

    | Value                | SQLite                                 |
    | -------------------- | -------------------------------------- |
    | `None`               | `NULL`                                 |
    | `int`                | `INTEGER`                              |
    | `float`              | `REAL`                                 |
    | `str`                | `TEXT`                                 |
    | `bytes`              | `BLOB`                                 |
    | path, list, map      | `BLOB` (converted with the `encoding`) |

    Note: `NaN` is stored as `NULL` by SQLite, and restored using the stored type.
    """
    match value.type:
        case ValueType.NONE:
            return None
        case ValueType.INTEGER | ValueType.DOUBLE | ValueType.STRING | ValueType.DATA:
            return value.value
        case _:
            # The type is stored in a separate column, so only the content is encoded
            return encoding.encodeValueContent(value)


def decodeContent(data: bytes, storedType: StoredType, encoding: ValueEncoding) -> Value:
    """
    Decode the content of a path, list or map.

    Raises
    ------
    InvalidValueError
        If the decoded value has a different type.
    """
    value = encoding.decodeValueContent(bytes(data), storedType.valueType)
    if value.type != storedType.valueType:
        raise InvalidValueError(f"Decoded {value.type} for a stored {storedType.valueType}")
    return value


def storedValue(code: int, raw: Any, encoding: ValueEncoding) -> Value:
    """
    Read a value stored in the database from a row.

    Parameters
    ----------
    code:
        The content of the `type` column
    raw:
        The content of the `value` column
    encoding:
        The encoding used to store paths, lists and maps

    Raises
    ------
    InvalidValueError
        If the type is unknown, the value can't be decoded, or the value is stored in a file
    """
    try:
        storedType = StoredType(code)
    except ValueError:
        if code >= FILE_OFFSET:
            raise InvalidValueError("Value stored in a file, but no file directory is configured") from None
        raise InvalidValueError(f"Unknown type {code}") from None
    match storedType:
        case StoredType.NONE:
            return Value(None)
        case StoredType.INTEGER:
            return Value(int(raw))
        case StoredType.DOUBLE:
            # SQLite converts NaN to NULL
            return Value(math.nan if raw is None else float(raw))
        case StoredType.STRING:
            return Value(str(raw))
        case StoredType.DATA:
            return Value(bytes(raw))
        case _:
            return decodeContent(raw, storedType, encoding)
