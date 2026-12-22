"""Small SQLite connection layer shared by future account/history repositories.

SQL belongs in repositories rather than FastAPI routes. This module manages
connections and transaction boundaries only; it makes no account-lifecycle,
history-retention, or authentication decisions and creates no application tables.
"""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


class DatabaseUnavailableError(RuntimeError):
    """Raised when the configured local database cannot be opened."""


class Database:
    """Open a separate connection per operation, with explicit cleanup.

    Do not share one SQLite connection across FastAPI request threads. Constructing
    this object does not touch disk; opening a transaction creates the database
    file if necessary. The caller supplies the path from approved configuration.
    """

    def __init__(self, path: Path):
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        """Open the local file and enforce relationships on every connection."""
        connection = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path)
            # Named columns keep repository code readable: row['machine_id'].
            connection.row_factory = sqlite3.Row
            # SQLite defaults to disabled FK checks; enable before any write.
            connection.execute("PRAGMA foreign_keys = ON")
            return connection
        except (OSError, sqlite3.Error) as exc:
            if connection is not None:
                connection.close()
            # Do not include SQL parameters, credentials or record data here.
            raise DatabaseUnavailableError(
                "Cannot open the local SQLite database. Check SQLITE_PATH and folder permissions."
            ) from exc

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Commit all work together, or roll back on any exception.

        Repositories must bind values with '?' parameters, never string-format
        user input into SQL. A successful transaction commits; failed multi-step
        changes leave no partial writes. The connection always closes afterward.
        """
        connection = self._connect()
        try:
            # Explicit BEGIN makes schema changes transactional too. We do not
            # use executescript(), which can commit outside this boundary.
            connection.execute("BEGIN")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()
