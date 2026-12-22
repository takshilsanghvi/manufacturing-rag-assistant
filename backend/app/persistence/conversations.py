"""Saved conversations and activity; each conversation has one immutable machine."""

from datetime import datetime, timezone
import json
import sqlite3
from uuid import uuid4

from backend.app.persistence.database import Database


def now():
    return datetime.now(timezone.utc).isoformat()


class ConversationBusy(RuntimeError):
    pass


class Conversations:
    def __init__(self, database: Database):
        self.database = database

    def initialize(self):
        with self.database.transaction() as connection:
            for sql in [
                """CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
                    machine_id TEXT NOT NULL REFERENCES machines(id), created_at TEXT NOT NULL)""",
                """CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id),
                    question TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL,
                    answer_json TEXT, evidence_json TEXT NOT NULL, configuration_json TEXT NOT NULL)""",
                "CREATE UNIQUE INDEX IF NOT EXISTS one_pending_turn ON turns(conversation_id) WHERE status = 'pending'",
            ]:
                connection.execute(sql)
            # Local V1 runs a single API process. Recover a request interrupted
            # by a previous process exit rather than blocking that chat forever.
            error = self.error_answer("The previous request was interrupted. Please retry.")
            connection.execute("UPDATE turns SET status = 'error', answer_json = ? WHERE status = 'pending'",
                               (json.dumps(error),))

    @staticmethod
    def error_answer(message):
        return {"status": "error", "message": message, "claims": [], "sources": [], "missing_information": []}

    def create(self, user_id: str, machine_id: str) -> dict:
        row = dict(id=str(uuid4()), user_id=user_id, machine_id=machine_id, created_at=now())
        with self.database.transaction() as connection:
            connection.execute("INSERT INTO conversations VALUES (?, ?, ?, ?)", tuple(row.values()))
        return row

    def get(self, conversation_id: str) -> dict | None:
        with self.database.transaction() as connection:
            row = connection.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
            return dict(row) if row else None

    def list_for(self, user_id: str, machine_id: str) -> list[dict]:
        with self.database.transaction() as connection:
            return [dict(row) for row in connection.execute(
                "SELECT c.*, (SELECT substr(t.question, 1, 64) FROM turns t "
                "WHERE t.conversation_id=c.id ORDER BY t.id LIMIT 1) AS title "
                "FROM conversations c WHERE user_id = ? AND machine_id = ? ORDER BY created_at DESC",
                (user_id, machine_id))]

    def turns(self, conversation_id: str) -> list[dict]:
        with self.database.transaction() as connection:
            rows = connection.execute("SELECT * FROM turns WHERE conversation_id = ? ORDER BY id", (conversation_id,))
            return [self.public_turn(dict(row)) for row in rows if row["status"] != "pending"]

    @staticmethod
    def public_turn(row):
        return {key: row[key] for key in ("id", "conversation_id", "question", "created_at")} | {
            "answer": json.loads(row["answer_json"])}

    def reserve_turn(self, conversation_id: str, question: str, configuration: dict) -> int:
        try:
            with self.database.transaction() as connection:
                cursor = connection.execute(
                    "INSERT INTO turns (conversation_id, question, created_at, status, evidence_json, configuration_json) "
                    "VALUES (?, ?, ?, 'pending', '[]', ?)", (conversation_id, question, now(), json.dumps(configuration)))
                return cursor.lastrowid
        except sqlite3.IntegrityError:
            raise ConversationBusy("This conversation already has a request in progress. Please wait.") from None

    def finish_turn(self, turn_id: int, answer: dict, evidence: list, configuration: dict):
        with self.database.transaction() as connection:
            connection.execute("UPDATE turns SET status = ?, answer_json = ?, evidence_json = ?, configuration_json = ? WHERE id = ?",
                               (answer["status"], json.dumps(answer), json.dumps(evidence), json.dumps(configuration), turn_id))

    def activity(self, limit: int = 100, offset: int = 0, *, turn_id: int | None = None) -> list[dict]:
        with self.database.transaction() as connection:
            rows = connection.execute(
                "SELECT t.*, c.machine_id, u.username FROM turns t "
                "JOIN conversations c ON t.conversation_id = c.id JOIN users u ON c.user_id = u.id "
                "WHERE t.status != 'pending' AND (? IS NULL OR t.id=?) ORDER BY t.id DESC LIMIT ? OFFSET ?",
                (turn_id, turn_id, limit, offset))
            return [self.public_turn(dict(row)) | {"username": row["username"], "machine_id": row["machine_id"],
                    "configuration": json.loads(row["configuration_json"]),
                    "retrieved_chunk_ids": [s["chunk_id"] for s in json.loads(row["evidence_json"])]} for row in rows]
