"""
Schema tests for soil-sqlite-python.

Tests schema creation, versioning, and integrity.
"""

import os
import sqlite3
import tempfile
import unittest

from soil_sqlite import SQLiteStorage
from soil_sqlite import schema


class TestSchemaCreation(unittest.TestCase):
    """Test schema creation."""

    def test_schema_created_on_init(self) -> None:
        """Test that schema is created when storage is initialized."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            # Check tables exist
            cursor = storage._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            tables = {row[0] for row in cursor.fetchall()}

            self.assertIn("path", tables)
            self.assertIn("samples", tables)

            storage.close()

    def test_schema_version_set(self) -> None:
        """Test that schema version is set correctly."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            cursor = storage._conn.execute("PRAGMA user_version")
            version = cursor.fetchone()[0]

            self.assertEqual(version, schema.SCHEMA_VERSION)

            storage.close()

    def test_path_table_structure(self) -> None:
        """Test path table structure."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            cursor = storage._conn.execute("PRAGMA table_info(path)")
            columns = {row[1]: row[2] for row in cursor.fetchall()}

            self.assertEqual(columns["id"], "INTEGER")
            self.assertEqual(columns["component"], "TEXT")
            self.assertEqual(columns["parent"], "INTEGER")

            storage.close()

    def test_samples_table_structure(self) -> None:
        """Test samples table structure."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            cursor = storage._conn.execute("PRAGMA table_info(samples)")
            columns = {row[1]: row[2] for row in cursor.fetchall()}

            self.assertEqual(columns["path"], "INTEGER")
            self.assertEqual(columns["timestamp"], "INTEGER")
            self.assertEqual(columns["type"], "INTEGER")
            self.assertEqual(columns["data_value"], "BLOB")
            self.assertEqual(columns["integer_value"], "INTEGER")
            self.assertEqual(columns["double_value"], "REAL")
            self.assertEqual(columns["string_value"], "TEXT")

            storage.close()

    def test_path_index_created(self) -> None:
        """Test that path index is created."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            cursor = storage._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
            indices = {row[0] for row in cursor.fetchall()}

            self.assertIn("idx_path_parent_component", indices)

            storage.close()


class TestSchemaVersion(unittest.TestCase):
    """Test schema version checking."""

    def test_check_version_on_new_db(self) -> None:
        """Test version check on a newly created database."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            version = schema.check_schema_version(storage._conn)
            self.assertEqual(version, schema.SCHEMA_VERSION)

            storage.close()

    def test_check_version_on_uninitialized_db(self) -> None:
        """Test version check on uninitialized database."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")

            # Create empty database (no schema)
            conn = sqlite3.connect(db_path)
            conn.close()

            # Try to check version
            conn = sqlite3.connect(db_path)
            with self.assertRaises(ValueError) as ctx:
                schema.check_schema_version(conn)
            self.assertIn("not initialized", str(ctx.exception))

            conn.close()

    def test_check_version_on_incompatible_db(self) -> None:
        """Test version check on incompatible database."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")

            # Create database with wrong version
            conn = sqlite3.connect(db_path)
            conn.execute("PRAGMA user_version = 999")
            conn.commit()
            conn.close()

            # Try to check version
            conn = sqlite3.connect(db_path)
            with self.assertRaises(ValueError) as ctx:
                schema.check_schema_version(conn)
            self.assertIn("Incompatible schema version", str(ctx.exception))

            conn.close()


class TestSchemaWithoutRowid(unittest.TestCase):
    """Test WITHOUT ROWID table optimization."""

    def test_samples_is_without_rowid(self) -> None:
        """Test that samples table uses WITHOUT ROWID."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            cursor = storage._conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='samples'"
            )
            row = cursor.fetchone()
            self.assertIsNotNone(row)
            sql = row[0]

            self.assertIn("WITHOUT ROWID", sql.upper())

            storage.close()


class TestSchemaConstraints(unittest.TestCase):
    """Test schema constraints."""

    def test_path_unique_constraint(self) -> None:
        """Test that path table has unique constraint on (parent, component)."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            # Insert a path
            storage._conn.execute(
                "INSERT INTO path (component, parent) VALUES (?, ?)",
                ("child", 0)
            )

            # Try to insert duplicate
            with self.assertRaises(sqlite3.IntegrityError):
                storage._conn.execute(
                    "INSERT INTO path (component, parent) VALUES (?, ?)",
                    ("child", 0)
                )

            storage.close()

    def test_samples_primary_key(self) -> None:
        """Test that samples table has composite primary key."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            # Insert path
            storage._conn.execute(
                "INSERT INTO path (component, parent) VALUES (?, ?)",
                ("test", 0)
            )
            path_id = storage._conn.execute("SELECT id FROM path").fetchone()[0]

            # Insert sample
            storage._conn.execute(
                "INSERT INTO samples (path, timestamp, type, string_value) VALUES (?, ?, ?, ?)",
                (path_id, 1000, 4, "value1")
            )

            # Try to insert duplicate (same path, same timestamp)
            # This should succeed due to UPSERT, not fail
            storage._conn.execute("""
                INSERT INTO samples (path, timestamp, type, string_value)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(path, timestamp) DO UPDATE SET
                    string_value = excluded.string_value
            """, (path_id, 1000, 4, "value2"))

            # Verify only one row exists
            cursor = storage._conn.execute(
                "SELECT COUNT(*) FROM samples WHERE path = ? AND timestamp = ?",
                (path_id, 1000)
            )
            count = cursor.fetchone()[0]
            self.assertEqual(count, 1)

            storage.close()

    def test_samples_foreign_key(self) -> None:
        """Test that samples table has foreign key to path table."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            db_path = os.path.join(temp_dir, "test.sqlite")
            storage = SQLiteStorage(db_path)

            # Enable foreign keys
            storage._conn.execute("PRAGMA foreign_keys = ON")

            # Try to insert sample with non-existent path
            with self.assertRaises(sqlite3.IntegrityError):
                storage._conn.execute(
                    "INSERT INTO samples (path, timestamp, type, string_value) VALUES (?, ?, ?, ?)",
                    (99999, 1000, 4, "value")
                )

            storage.close()


if __name__ == "__main__":
    unittest.main()
