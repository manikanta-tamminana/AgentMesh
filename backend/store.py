"""SQLite-backed entity store with transaction boundaries and durable replay keys."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

TABLES = (
    "agents",
    "tasks",
    "events",
    "reputation_events",
    "receipts",
    "attacks",
    "reviews",
    "settings",
)


class Store:
    def __init__(self, db_path):
        if str(db_path) != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(db_path), check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=5000")
        # Table names are fixed internal identifiers, never caller input.
        for table in TABLES:
            self.db.execute(
                f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS nonces (agent_id TEXT NOT NULL, nonce TEXT NOT NULL, "
            "timestamp INTEGER NOT NULL, PRIMARY KEY(agent_id, nonce))"
        )

    @contextmanager
    def transaction(self):
        if self.db.in_transaction:
            yield
            return
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def put(self, table, item):
        self.db.execute(
            f"INSERT INTO {table}(id, value) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET value=excluded.value",
            (item["id"], json.dumps(item, ensure_ascii=False, allow_nan=False)),
        )

    def get(self, table, key):
        row = self.db.execute(f"SELECT value FROM {table} WHERE id=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def all(self, table, newest_first=False):
        direction = "DESC" if newest_first else "ASC"
        return [
            json.loads(row[0])
            for row in self.db.execute(f"SELECT value FROM {table} ORDER BY rowid {direction}")
        ]

    def clear(self):
        # Keep nonces until timestamp expiry even across demo reset.
        for table in TABLES:
            self.db.execute(f"DELETE FROM {table}")
