"""SQLite storage: posts we have read, the reply queue, feedback, profile and run history."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    id TEXT PRIMARY KEY,
    author_username TEXT NOT NULL,
    author_name TEXT,
    author_bio TEXT,
    author_followers INTEGER,
    text TEXT NOT NULL,
    created_at TEXT,
    url TEXT,
    likes INTEGER DEFAULT 0,
    replies INTEGER DEFAULT 0,
    reposts INTEGER DEFAULT 0,
    matched_by TEXT,
    fetched_at TEXT NOT NULL
);

-- One row per post that triage looked at. status: skipped_by_ai | pending | sent | skipped
CREATE TABLE IF NOT EXISTS items (
    post_id TEXT PRIMARY KEY REFERENCES posts(id),
    score INTEGER NOT NULL,
    reason TEXT,
    angle TEXT,
    drafts TEXT,            -- JSON list of {text, mode, context_used}
    thread TEXT,            -- JSON list of replies other people left, as fetched when picked
    status TEXT NOT NULL,
    final_text TEXT,
    skip_reason TEXT,
    run_id INTEGER,
    direction TEXT,
    heat REAL,
    action TEXT,            -- what I did on X: reply | repost
    suggested_action TEXT,  -- what the drafter suggested
    created_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS cursors (
    query TEXT PRIMARY KEY,
    since_id TEXT
);

-- When each search last ran, so a round can spend its few searches on the ones most overdue.
CREATE TABLE IF NOT EXISTS searched (
    key TEXT PRIMARY KEY,
    at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    data TEXT NOT NULL
);

-- Who the person follows on X, refreshed now and then (see pipeline.following_of).
CREATE TABLE IF NOT EXISTS following (
    handle TEXT PRIMARY KEY,
    accounts TEXT NOT NULL,   -- JSON list of handles
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,       -- running | done | failed
    searches INTEGER DEFAULT 0,
    posts_read INTEGER DEFAULT 0,
    posts_new INTEGER DEFAULT 0,
    picked INTEGER DEFAULT 0,
    x_cost_usd REAL DEFAULT 0,
    llm_cost_usd REAL DEFAULT 0,
    error TEXT,
    summary TEXT,               -- what happened, in words for the person
    columns TEXT                -- JSON: what each column got, [{name, searches, new, picked}]
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)
            cols = {r["name"] for r in c.execute("PRAGMA table_info(items)")}
            # Databases created before these columns existed.
            for col, kind in (("direction", "TEXT"), ("heat", "REAL"), ("action", "TEXT"),
                              ("suggested_action", "TEXT")):
                if col not in cols:
                    c.execute(f"ALTER TABLE items ADD COLUMN {col} {kind}")
            cols = {r["name"] for r in c.execute("PRAGMA table_info(runs)")}
            for col, kind in (("searches", "INTEGER DEFAULT 0"), ("summary", "TEXT"), ("columns", "TEXT")):
                if col not in cols:
                    c.execute(f"ALTER TABLE runs ADD COLUMN {col} {kind}")

    @contextmanager
    def conn(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    # --- profile ---
    def get_profile(self) -> dict | None:
        with self.conn() as c:
            row = c.execute("SELECT data FROM profile WHERE id = 1").fetchone()
        return json.loads(row["data"]) if row else None

    def save_profile(self, data: dict) -> None:
        with self.conn() as c:
            c.execute(
                "INSERT INTO profile (id, data) VALUES (1, ?) "
                "ON CONFLICT(id) DO UPDATE SET data = excluded.data",
                (json.dumps(data),),
            )

    # --- cursors ---
    def get_since_id(self, query: str) -> str | None:
        with self.conn() as c:
            row = c.execute("SELECT since_id FROM cursors WHERE query = ?", (query,)).fetchone()
        return row["since_id"] if row else None

    def set_since_id(self, query: str, since_id: str) -> None:
        with self.conn() as c:
            c.execute(
                "INSERT INTO cursors (query, since_id) VALUES (?, ?) "
                "ON CONFLICT(query) DO UPDATE SET since_id = excluded.since_id",
                (query, since_id),
            )

    def searched_at(self) -> dict[str, str]:
        with self.conn() as c:
            return {r["key"]: r["at"] for r in c.execute("SELECT key, at FROM searched")}

    def mark_searched(self, key: str) -> None:
        with self.conn() as c:
            c.execute("INSERT INTO searched (key, at) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET at = excluded.at",
                      (key, now()))

    # --- posts ---
    def insert_posts(self, posts: list[dict]) -> list[dict]:
        """Store posts; return only the ones we had not seen before."""
        fresh = []
        with self.conn() as c:
            for p in posts:
                cur = c.execute(
                    "INSERT OR IGNORE INTO posts (id, author_username, author_name, author_bio, "
                    "author_followers, text, created_at, url, likes, replies, reposts, matched_by, fetched_at) "
                    "VALUES (:id, :author_username, :author_name, :author_bio, :author_followers, :text, "
                    ":created_at, :url, :likes, :replies, :reposts, :matched_by, :fetched_at)",
                    {**p, "fetched_at": now()},
                )
                if cur.rowcount:
                    fresh.append(p)
        return fresh

    def unscored(self, since: str) -> list[dict]:
        """Posts read since `since` that no round finished with, because it was cut off."""
        with self.conn() as c:
            rows = c.execute("SELECT * FROM posts WHERE fetched_at >= ? AND id NOT IN (SELECT post_id FROM items)",
                             (since,)).fetchall()
        return [dict(r) for r in rows]

    def update_authors(self, posts: list[dict]) -> None:
        with self.conn() as c:
            c.executemany("UPDATE posts SET author_username = :author_username, author_name = :author_name, "
                          "author_bio = :author_bio, author_followers = :author_followers, url = :url "
                          "WHERE id = :id", posts)

    # --- items ---
    def insert_item(self, post_id: str, score: int, reason: str, angle: str,
                    drafts: list[dict] | None, status: str, run_id: int,
                    thread: list[dict] | None = None, direction: str | None = None,
                    heat: float | None = None, suggested_action: str | None = None) -> None:
        with self.conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO items (post_id, score, reason, angle, drafts, thread, status, run_id, "
                "direction, heat, suggested_action, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (post_id, score, reason, angle, json.dumps(drafts or []), json.dumps(thread or []),
                 status, run_id, direction, heat, suggested_action, now()),
            )

    def list_items(self, status: str) -> list[dict]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT i.*, p.author_username, p.author_name, p.author_bio, p.author_followers, "
                "p.text, p.created_at AS post_created_at, p.url, p.likes, p.replies, p.reposts, p.matched_by "
                "FROM items i JOIN posts p ON p.id = i.post_id WHERE i.status = ? "
                "ORDER BY i.score DESC, i.created_at DESC",
                (status,),
            ).fetchall()
        return [_item(r) for r in rows]

    def spare(self, min_score: int, since: str) -> list[dict]:
        """Posts that scored well but did not fit the daily cap, best first. One skipped for a reason
        (too many by the same person) stays skipped."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT i.post_id, i.score, i.direction, i.heat, i.suggested_action, i.run_id, p.* "
                "FROM items i JOIN posts p ON p.id = i.post_id WHERE i.status = 'skipped_by_ai' "
                "AND COALESCE(i.reason, '') = '' AND i.score >= ? AND p.created_at >= ? ORDER BY i.score DESC",
                (min_score, since),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_item(self, post_id: str) -> dict | None:
        with self.conn() as c:
            row = c.execute(
                "SELECT i.*, p.author_username, p.author_name, p.author_bio, p.author_followers, "
                "p.text, p.created_at AS post_created_at, p.url, p.likes, p.replies, p.reposts, p.matched_by "
                "FROM items i JOIN posts p ON p.id = i.post_id WHERE i.post_id = ?",
                (post_id,),
            ).fetchone()
        return _item(row) if row else None

    def update_drafts(self, post_id: str, drafts: list[dict]) -> None:
        with self.conn() as c:
            c.execute("UPDATE items SET drafts = ? WHERE post_id = ?", (json.dumps(drafts), post_id))

    def decide(self, post_id: str, status: str, final_text: str | None = None,
               skip_reason: str | None = None, action: str | None = None) -> None:
        with self.conn() as c:
            c.execute(
                "UPDATE items SET status = ?, final_text = ?, skip_reason = ?, action = ?, decided_at = ? "
                "WHERE post_id = ?",
                (status, final_text, skip_reason, action, now(), post_id),
            )

    def picked_by_author(self, since: str, exclude_direction: str | None = None) -> dict[str, int]:
        """How many posts by each author (lowercase handle) were put in front of me since `since`."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT LOWER(p.author_username) AS a, COUNT(*) AS n FROM items i JOIN posts p ON p.id = i.post_id "
                "WHERE i.status != 'skipped_by_ai' AND i.created_at >= ? AND COALESCE(i.direction, '') != ? "
                "GROUP BY a",
                (since, exclude_direction or ""),
            ).fetchall()
        return {r["a"]: r["n"] for r in rows}

    def picked_by_direction(self, since: str) -> dict[str, int]:
        """How many posts each direction has put in front of me since `since`."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT COALESCE(direction, '') AS d, COUNT(*) AS n FROM items "
                "WHERE status != 'skipped_by_ai' AND created_at >= ? GROUP BY d",
                (since,),
            ).fetchall()
        return {r["d"]: r["n"] for r in rows}

    def drafted_since(self, since: str) -> list[str]:
        """Every draft written since `since`, oldest first, so later drafts do not repeat them."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT drafts FROM items WHERE status != 'skipped_by_ai' AND created_at >= ? ORDER BY created_at",
                (since,),
            ).fetchall()
        return [d["text"] for r in rows for d in json.loads(r["drafts"] or "[]")]

    def recent_feedback(self, limit: int = 12) -> list[dict]:
        """The latest replies I sent or drafts I skipped, used as examples for the drafter."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT i.status, i.drafts, i.final_text, i.skip_reason, i.action, p.text, p.author_username "
                "FROM items i JOIN posts p ON p.id = i.post_id "
                "WHERE i.status IN ('sent', 'skipped') ORDER BY i.decided_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            drafts = json.loads(r["drafts"] or "[]")
            out.append({
                "status": r["status"],
                "post": r["text"],
                "author": r["author_username"],
                "first_draft": drafts[0]["text"] if drafts else "",
                "final_text": r["final_text"],
                "skip_reason": r["skip_reason"],
                "action": r["action"],
            })
        return out

    # --- following ---
    def get_following(self, handle: str) -> tuple[list[str], str] | None:
        with self.conn() as c:
            row = c.execute("SELECT accounts, fetched_at FROM following WHERE handle = ?", (handle,)).fetchone()
        return (json.loads(row["accounts"]), row["fetched_at"]) if row else None

    def save_following(self, handle: str, accounts: list[str]) -> None:
        with self.conn() as c:
            c.execute(
                "INSERT INTO following (handle, accounts, fetched_at) VALUES (?, ?, ?) "
                "ON CONFLICT(handle) DO UPDATE SET accounts = excluded.accounts, fetched_at = excluded.fetched_at",
                (handle, json.dumps(accounts), now()),
            )

    # --- runs ---
    def close_interrupted(self) -> None:
        with self.conn() as c:
            c.execute("UPDATE runs SET status = 'failed', error = 'Interrupted', finished_at = ?, summary = "
                      "'The app restarted during the search. Press Find posts to finish it.' WHERE status = 'running'", (now(),))

    def start_run(self) -> int:
        self.close_interrupted()
        with self.conn() as c:
            cur = c.execute("INSERT INTO runs (started_at, status) VALUES (?, 'running')", (now(),))
            return cur.lastrowid

    def finish_run(self, run_id: int, **fields) -> None:
        fields["finished_at"] = now()
        cols = ", ".join(f"{k} = :{k}" for k in fields)
        with self.conn() as c:
            c.execute(f"UPDATE runs SET {cols} WHERE id = :id", {**fields, "id": run_id})

    def latest_run(self) -> dict | None:
        with self.conn() as c:
            row = c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        return {**dict(row), "columns": json.loads(row["columns"] or "[]")} if row else None

    def counts(self, fresh_since: str = "") -> dict:
        """How many posts each page has. Waiting posts made before `fresh_since` count as "older"."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT CASE WHEN i.status = 'pending' AND p.created_at != '' AND p.created_at < ? THEN 'older' "
                "ELSE i.status END AS page, COUNT(*) AS n FROM items i JOIN posts p ON p.id = i.post_id GROUP BY page",
                (fresh_since,),
            ).fetchall()
        return {r["page"]: r["n"] for r in rows}


def _item(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["drafts"] = json.loads(d.get("drafts") or "[]")
    d["thread"] = json.loads(d.get("thread") or "[]")
    return d
