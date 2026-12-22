"""Account and grant queries using bound parameters and atomic transactions."""

import re
import sqlite3
from uuid import uuid4

from backend.app.persistence.database import Database

MACHINES = [
    {"id": "MX-101", "name": "AsterMix 500", "floor": 1},
    {"id": "PR-202", "name": "ForgeForm 80", "floor": 2},
    {"id": "PK-303", "name": "SealPack 40", "floor": 3},
]


class AccountConflict(ValueError):
    pass


class Accounts:
    def __init__(self, database: Database):
        self.database = database

    def initialize(self) -> None:
        # Minimal schema for approved account creation and grants only. History,
        # reset, deletion and account-deactivation policies are not implemented.
        statements = [
            """CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'worker'))
            )""",
            """CREATE TABLE IF NOT EXISTS machines (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, floor INTEGER NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS machine_grants (
                user_id TEXT NOT NULL REFERENCES users(id),
                machine_id TEXT NOT NULL REFERENCES machines(id),
                PRIMARY KEY (user_id, machine_id)
            )""",
        ]
        with self.database.transaction() as connection:
            for statement in statements:
                connection.execute(statement)
            for machine in MACHINES:
                connection.execute(
                    "INSERT OR IGNORE INTO machines (id, name, floor) VALUES (?, ?, ?)",
                    (machine["id"], machine["name"], machine["floor"]),
                )

    def find_user(self, username: str) -> dict | None:
        with self.database.transaction() as connection:
            row = connection.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            return dict(row) if row else None

    def create(self, username: str, password_hash: str, *, bootstrap: bool = False,
               machine_ids: list[str] | None = None) -> dict:
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{3,64}", username):
            raise ValueError("Username must be 3-64 letters, digits, dots, hyphens or underscores.")
        grants = set(machine_ids or [])
        if not grants.issubset({m["id"] for m in MACHINES}):
            raise ValueError("Unknown machine ID.")
        user = {"id": str(uuid4()), "username": username, "role": "admin" if bootstrap else "worker"}
        try:
            with self.database.transaction() as connection:
                if bootstrap and connection.execute("SELECT 1 FROM users WHERE role = 'admin'").fetchone():
                    raise AccountConflict("An administrator already exists; bootstrap cannot run again.")
                connection.execute(
                    "INSERT INTO users (id, username, password_hash, role) VALUES (?, ?, ?, ?)",
                    (user["id"], username, password_hash, user["role"]),
                )
                for machine_id in grants:
                    connection.execute("INSERT INTO machine_grants VALUES (?, ?)", (user["id"], machine_id))
        except sqlite3.IntegrityError as exc:
            raise AccountConflict("Username already exists.") from exc
        return user

    def workers(self) -> list[dict]:
        with self.database.transaction() as connection:
            return [dict(row) for row in connection.execute(
                "SELECT id, username, role FROM users WHERE role = 'worker' ORDER BY username")]

    def allowed_machines(self, user: dict) -> list[dict]:
        with self.database.transaction() as connection:
            if user["role"] == "admin":
                rows = connection.execute("SELECT * FROM machines ORDER BY floor")
            else:
                rows = connection.execute(
                    "SELECT m.* FROM machines m JOIN machine_grants g ON g.machine_id = m.id "
                    "WHERE g.user_id = ? ORDER BY m.floor", (user["id"],))
            return [dict(row) for row in rows]

    def replace_grants(self, worker_id: str, machine_ids: list[str]) -> bool:
        grants = set(machine_ids)
        if not grants.issubset({m["id"] for m in MACHINES}):
            raise ValueError("Unknown machine ID.")
        with self.database.transaction() as connection:
            if not connection.execute("SELECT 1 FROM users WHERE id = ? AND role = 'worker'", (worker_id,)).fetchone():
                return False
            connection.execute("DELETE FROM machine_grants WHERE user_id = ?", (worker_id,))
            for machine_id in grants:
                connection.execute("INSERT INTO machine_grants VALUES (?, ?)", (worker_id, machine_id))
        return True
