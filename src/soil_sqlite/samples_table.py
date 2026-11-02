"""
Samples table handling for soil-sqlite-python.

Stores and retrieves timestamped values, with support for:
- Primitive types stored directly in columns
- Complex types (path, list, map) encoded as JSON in data_value column
- Dual-format reading (Python and Swift JSON formats)
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from soil.data import Sample, SampleTree, Timestamp, Value, ValueType

from .encoding import JsonEncoding
from .error import SQLiteOperation

if TYPE_CHECKING:
    from .error import SQLiteErrorHandler


class SamplesTable:
    """
    Manages the samples table for storing timestamped values.
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        error_handler: SQLiteErrorHandler | None = None
    ) -> None:
        """
        Create a samples table interface.

        Parameters
        ----------
        conn : sqlite3.Connection
            The database connection.
        error_handler : SQLiteErrorHandler | None, optional
            Error handler callback.
        """
        self.conn = conn
        self.error_handler = error_handler
        self.encoding = JsonEncoding()

    def upsert(self, path_id: int, samples: list[Sample]) -> None:
        """
        Insert or update samples for a path.

        Uses UPSERT logic: existing samples with the same timestamp are replaced.

        Parameters
        ----------
        path_id : int
            The integer ID of the path.
        samples : list[Sample]
            The samples to insert or update.
        """
        if not samples:
            return

        for sample in samples:
            try:
                self._upsert_single(path_id, sample)
            except Exception as e:
                if self.error_handler:
                    self.error_handler(
                        SQLiteOperation.WRITE_SAMPLES,
                        None,  # path not available here
                        path_id,
                        e
                    )

    def _upsert_single(self, path_id: int, sample: Sample) -> None:
        """
        Insert or update a single sample.

        Parameters
        ----------
        path_id : int
            The path ID.
        sample : Sample
            The sample to insert.
        """
        value = sample.value
        timestamp_ms = int(sample.time.timeIntervalSince1970 * 1000)

        # Determine type and column values
        type_id, data_value, int_value, double_value, string_value = \
            self._encode_value(value)

        # UPSERT
        self.conn.execute("""
            INSERT INTO samples (path, timestamp, type, data_value, integer_value, double_value, string_value)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(path, timestamp) DO UPDATE SET
                type = excluded.type,
                data_value = excluded.data_value,
                integer_value = excluded.integer_value,
                double_value = excluded.double_value,
                string_value = excluded.string_value
        """, (path_id, timestamp_ms, type_id, data_value, int_value, double_value, string_value))

    def _encode_value(self, value: Value) -> tuple[int, bytes | None, int | None, float | None, str | None]:
        """
        Encode a Value for storage.

        Returns
        -------
        tuple
            (type_id, data_value, integer_value, double_value, string_value)
        """
        type_id = self._get_type_id(value)

        if value.type == ValueType.NONE:
            return (type_id, None, None, None, None)
        elif value.type == ValueType.INTEGER:
            return (type_id, None, value.intValue, None, None)
        elif value.type == ValueType.DOUBLE:
            return (type_id, None, None, value.doubleValue, None)
        elif value.type == ValueType.STRING:
            return (type_id, None, None, None, value.stringValue)
        elif value.type == ValueType.DATA:
            return (type_id, value.dataValue, None, None, None)
        elif value.type in (ValueType.PATH, ValueType.LIST, ValueType.MAP):
            # Complex types: encode as JSON
            encoded = self.encoding.encode(value)
            return (type_id, encoded, None, None, None)
        else:
            raise ValueError(f"Unknown value type: {value.type}")

    def _get_type_id(self, value: Value) -> int:
        """
        Get the type ID for a value.

        Matches Swift's ValueType.columnId for cross-compatibility.
        """
        type_mapping = {
            ValueType.NONE: 0,
            ValueType.DATA: 1,
            ValueType.INTEGER: 2,
            ValueType.DOUBLE: 3,
            ValueType.STRING: 4,
            ValueType.PATH: 5,
            ValueType.LIST: 6,
            ValueType.MAP: 7,
        }
        return type_mapping[value.type]

    def get_samples(
        self,
        path_id: int,
        start: Timestamp | None = None,
        end: Timestamp | None = None,
        limit: int | None = None
    ) -> list[Sample]:
        """
        Get samples for a path in a time range.

        Parameters
        ----------
        path_id : int
            The path ID.
        start : Timestamp | None, optional
            Start of range (exclusive). None means from beginning.
        end : Timestamp | None, optional
            End of range (inclusive). None means to end.
        limit : int | None, optional
            Maximum number of samples to return.

        Returns
        -------
        list[Sample]
            The samples in the range.
        """
        try:
            return self._get_samples(path_id, start, end, limit)
        except Exception as e:
            if self.error_handler:
                self.error_handler(
                    SQLiteOperation.READ_SAMPLES,
                    None,
                    path_id,
                    e
                )
            return []

    def _get_samples(
        self,
        path_id: int,
        start: Timestamp | None,
        end: Timestamp | None,
        limit: int | None
    ) -> list[Sample]:
        """Internal implementation of get_samples."""
        # Build WHERE clause
        conditions = ["path = ?"]
        params: list = [path_id]

        if start is not None and end is not None:
            # Both specified - determine order
            start_ms = int(start.timeIntervalSince1970 * 1000)
            end_ms = int(end.timeIntervalSince1970 * 1000)
            if start_ms >= end_ms:
                # Descending order
                conditions.append("timestamp <= ?")
                params.append(end_ms)
                conditions.append("timestamp > ?")
                params.append(start_ms)
                order = "DESC"
            else:
                # Ascending order
                conditions.append("timestamp > ?")
                params.append(start_ms)
                conditions.append("timestamp <= ?")
                params.append(end_ms)
                order = "ASC"
        elif start is not None:
            # Only start - ascending from start
            start_ms = int(start.timeIntervalSince1970 * 1000)
            conditions.append("timestamp > ?")
            params.append(start_ms)
            order = "ASC"
        elif end is not None:
            # Only end - descending to end
            end_ms = int(end.timeIntervalSince1970 * 1000)
            conditions.append("timestamp <= ?")
            params.append(end_ms)
            order = "DESC"
        else:
            # No range - ascending order
            order = "ASC"

        query = f"SELECT timestamp, type, data_value, integer_value, double_value, string_value FROM samples WHERE {' AND '.join(conditions)} ORDER BY timestamp {order}"
        if limit is not None:
            query += f" LIMIT {limit}"

        cursor = self.conn.execute(query, params)
        samples = []
        for row in cursor.fetchall():
            try:
                sample = self._decode_row(row)
                if sample is not None:
                    samples.append(sample)
            except Exception as e:
                if self.error_handler:
                    self.error_handler(
                        SQLiteOperation.READ_SAMPLES,
                        None,
                        path_id,
                        e
                    )
                # Skip corrupted samples (best-effort)

        return samples

    def _decode_row(self, row: tuple) -> Sample | None:
        """
        Decode a database row to a Sample.

        Parameters
        ----------
        row : tuple
            (timestamp_ms, type_id, data_value, integer_value, double_value, string_value)

        Returns
        -------
        Sample | None
            The decoded sample, or None if the value cannot be decoded.
        """
        timestamp_ms, type_id, data_value, int_value, double_value, string_value = row

        # Convert timestamp to Timestamp
        timestamp = Timestamp.fromTimeIntervalSince1970(timestamp_ms / 1000.0)

        # Decode value based on type
        value = self._decode_value(type_id, data_value, int_value, double_value, string_value)
        if value is None:
            return None

        return Sample(value, timestamp)

    def _decode_value(
        self,
        type_id: int,
        data_value: bytes | None,
        int_value: int | None,
        double_value: float | None,
        string_value: str | None
    ) -> Value | None:
        """Decode a value from column data."""
        # Map type ID to ValueType
        id_to_type = {
            0: ValueType.NONE,
            1: ValueType.DATA,
            2: ValueType.INTEGER,
            3: ValueType.DOUBLE,
            4: ValueType.STRING,
            5: ValueType.PATH,
            6: ValueType.LIST,
            7: ValueType.MAP,
        }

        if type_id not in id_to_type:
            raise ValueError(f"Unknown type ID: {type_id}")

        value_type = id_to_type[type_id]

        if value_type == ValueType.NONE:
            return Value(None)
        elif value_type == ValueType.DATA:
            return Value(data_value if data_value is not None else b"")
        elif value_type == ValueType.INTEGER:
            return Value(int_value if int_value is not None else 0)
        elif value_type == ValueType.DOUBLE:
            return Value(double_value if double_value is not None else 0.0)
        elif value_type == ValueType.STRING:
            return Value(string_value if string_value is not None else "")
        elif value_type in (ValueType.PATH, ValueType.LIST, ValueType.MAP):
            # Complex types: decode from JSON
            if data_value is None:
                raise ValueError(f"Missing data_value for complex type {value_type}")
            return self.encoding.decode(data_value)
        else:
            raise ValueError(f"Unknown value type: {value_type}")

    def delete(
        self,
        path_id: int,
        start: Timestamp | None = None,
        end: Timestamp | None = None
    ) -> None:
        """
        Delete samples for a path in a time range.

        Parameters
        ----------
        path_id : int
            The path ID.
        start : Timestamp | None, optional
            Start of range (exclusive). None means from beginning.
        end : Timestamp | None, optional
            End of range (inclusive). None means to end.
        """
        try:
            self._delete(path_id, start, end)
        except Exception as e:
            if self.error_handler:
                self.error_handler(
                    SQLiteOperation.DELETE_SAMPLES,
                    None,
                    path_id,
                    e
                )

    def _delete(
        self,
        path_id: int,
        start: Timestamp | None,
        end: Timestamp | None
    ) -> None:
        """Internal implementation of delete."""
        conditions = ["path = ?"]
        params: list = [path_id]

        if start is not None and end is not None:
            start_ms = int(start.timeIntervalSince1970 * 1000)
            end_ms = int(end.timeIntervalSince1970 * 1000)
            if start_ms >= end_ms:
                # Reverse order: delete where end <= timestamp < start
                conditions.append("timestamp <= ?")
                params.append(start_ms)
                conditions.append("timestamp > ?")
                params.append(end_ms)
            else:
                # Normal order: delete where start < timestamp <= end
                conditions.append("timestamp > ?")
                params.append(start_ms)
                conditions.append("timestamp <= ?")
                params.append(end_ms)
        elif start is not None:
            start_ms = int(start.timeIntervalSince1970 * 1000)
            conditions.append("timestamp > ?")
            params.append(start_ms)
        elif end is not None:
            end_ms = int(end.timeIntervalSince1970 * 1000)
            conditions.append("timestamp <= ?")
            params.append(end_ms)

        query = f"DELETE FROM samples WHERE {' AND '.join(conditions)}"
        self.conn.execute(query, params)

    def get_current_sample(self, path_id: int) -> Sample | None:
        """
        Get the current sample for a path.

        The current sample is the one with the latest timestamp
        that is not in the future (compared to now).

        Parameters
        ----------
        path_id : int
            The path ID.

        Returns
        -------
        Sample | None
            The current sample, or None if no samples exist.
        """
        now_ms = int(Timestamp.current().timeIntervalSince1970 * 1000)
        cursor = self.conn.execute(
            """
            SELECT timestamp, type, data_value, integer_value, double_value, string_value
            FROM samples
            WHERE path = ? AND timestamp <= ?
            ORDER BY timestamp DESC
            LIMIT 1
            """,
            (path_id, now_ms)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return self._decode_row(row)
