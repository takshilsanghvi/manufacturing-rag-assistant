"""Offline transaction checks; application tables and accounts do not exist yet."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from backend.app.persistence.database import Database, DatabaseUnavailableError


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "state" / "test.sqlite3"
        self.database = Database(self.path)

    def create_example_table(self):
        # These are disposable test tables, not a proposed account schema.
        with self.database.transaction() as connection:
            connection.execute("CREATE TABLE example (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")

    def test_constructor_has_no_disk_side_effects(self):
        self.assertFalse(self.path.parent.exists())

    def test_success_commits_and_returns_named_columns(self):
        self.create_example_table()
        with self.database.transaction() as connection:
            connection.execute("INSERT INTO example (label) VALUES (?)", ("MX-101",))
        with self.database.transaction() as connection:
            row = connection.execute("SELECT label FROM example").fetchone()
            self.assertEqual(row["label"], "MX-101")

    def test_failure_rolls_back_the_entire_operation(self):
        self.create_example_table()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.database.transaction() as connection:
                connection.execute("INSERT INTO example (label) VALUES (?)", ("first",))
                connection.execute("INSERT INTO example (label) VALUES (?)", (None,))
        with self.database.transaction() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM example").fetchone()[0], 0)

    def test_foreign_key_violations_are_rejected(self):
        with self.database.transaction() as connection:
            connection.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
            connection.execute("CREATE TABLE child (parent_id INTEGER REFERENCES parent(id))")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.database.transaction() as connection:
                connection.execute("INSERT INTO child (parent_id) VALUES (?)", (999,))

    def test_connection_closes_after_success_or_failure(self):
        for fail in (False, True):
            try:
                with self.database.transaction() as connection:
                    if fail:
                        raise ValueError("test exception")
            except ValueError:
                pass
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")

    def test_invalid_path_has_a_clear_configuration_error(self):
        blocker = Path(self.temp.name) / "not_a_directory"
        blocker.write_text("file")
        database = Database(blocker / "test.sqlite3")
        with self.assertRaisesRegex(DatabaseUnavailableError, "SQLITE_PATH"):
            with database.transaction():
                self.fail("An invalid database path must not open successfully")


if __name__ == "__main__":
    unittest.main()
