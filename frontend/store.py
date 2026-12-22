"""SQLite storage for local browser chats. No credentials or system prompts are stored."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import time

DATABASE = Path(__file__).parent / "data" / "chats.sqlite3"


@contextmanager
def connection():
    DATABASE.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(DATABASE)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        yield db


def setup():
    with connection() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS chats (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, updated INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS exchanges (
                id INTEGER PRIMARY KEY, chat_id TEXT REFERENCES chats(id) ON DELETE CASCADE,
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS chat_exchanges ON exchanges(chat_id, id);
        """)


def chats():
    with connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM chats ORDER BY updated DESC")]


def exchanges(chat_id):
    with connection() as db:
        rows = db.execute("SELECT payload FROM exchanges WHERE chat_id=? ORDER BY id", (chat_id,))
        return [json.loads(row[0]) for row in rows]


def save(chat_id, exchange):
    now = int(time.time() * 1000)
    title = " ".join(exchange["question"].split())[:70]
    with connection() as db:
        db.execute("""INSERT INTO chats VALUES(?,?,?) ON CONFLICT(id)
                      DO UPDATE SET updated=excluded.updated""", (chat_id, title, now))
        return db.execute("INSERT INTO exchanges(chat_id,payload) VALUES(?,?)",
                          (chat_id, json.dumps(exchange))).lastrowid


def email_outcome(exchange, status, message):
    chat_id, exchange_id = exchange
    with connection() as db:
        row = db.execute("SELECT payload FROM exchanges WHERE id=? AND chat_id=?",
                         (exchange_id, chat_id)).fetchone()
        if row:
            record = json.loads(row["payload"])
            record.update(email_status=status, answer=message)
            db.execute("UPDATE exchanges SET payload=? WHERE id=? AND chat_id=?",
                       (json.dumps(record), exchange_id, chat_id))


def rename(chat_id, title):
    with connection() as db:
        db.execute("UPDATE chats SET title=? WHERE id=?", (title, chat_id))


def delete(chat_id):
    with connection() as db:
        db.execute("DELETE FROM chats WHERE id=?", (chat_id,))


def metrics():
    """Only return measured chat data. Count reused calls separately from executions."""
    from collections import Counter

    providers, tools = Counter(), Counter()
    seconds = tokens = runs = complete = failed = reused = unknown = 0
    with connection() as db:
        for row in db.execute("SELECT payload FROM exchanges"):
            item = json.loads(row[0])
            runs += 1
            complete += not item["error"]
            seconds += item["seconds"]
            tokens += item["total_tokens"] or 0
            unknown += item["total_tokens"] is None
            providers.update(item["providers"])
            for step in item["steps"]:
                for call in step["calls"]:
                    if call["status"] == "reused":
                        reused += 1
                    elif call["status"] != "invalid":
                        tools[call["name"]] += 1
                        failed += call["status"] == "error"
    return dict(runs=runs, complete=complete, tokens=tokens, unknown=unknown,
                average=round(seconds / runs, 2) if runs else None, failed=failed,
                providers=providers, tools=tools, reused=reused)
