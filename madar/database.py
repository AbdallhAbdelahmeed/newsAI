"""قاعدة البيانات (SQLite): تخزين المصادر والأخبار والأحداث والأدلة وسجل التجارب."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .config import CONFIG
from .models import Article, Event, Evidence, Source, Stance, Status, now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY, name TEXT, url TEXT, agency TEXT,
    category TEXT, cost INTEGER, reliability REAL
);
CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY, source_id TEXT, agency TEXT, title TEXT, text TEXT,
    url TEXT, published_at TEXT, category TEXT, keywords TEXT, event_id TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY, title TEXT, claim TEXT, category TEXT, status TEXT,
    support_score REAL, independent_sources INTEGER, updated_at TEXT, article_ids TEXT
);
CREATE TABLE IF NOT EXISTS evidence (
    event_id TEXT, article_id TEXT, source_id TEXT, agency TEXT,
    stance TEXT, snippet TEXT, url TEXT
);
CREATE TABLE IF NOT EXISTS fetch_log (
    run_id INTEGER, source_id TEXT, fetched INTEGER, useful INTEGER
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, started_at TEXT, finished_at TEXT, state TEXT,
    trigger TEXT, budget INTEGER, summary TEXT
);
CREATE TABLE IF NOT EXISTS collection_settings (
    id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER, interval_minutes INTEGER, budget INTEGER
);
CREATE TABLE IF NOT EXISTS article_versions (
    article_id TEXT, title TEXT, text TEXT, replaced_at TEXT
);
CREATE INDEX IF NOT EXISTS fetch_by_run ON fetch_log(run_id);
CREATE INDEX IF NOT EXISTS fetch_by_source ON fetch_log(source_id, run_id);
CREATE INDEX IF NOT EXISTS evidence_by_event ON evidence(event_id);
CREATE TABLE IF NOT EXISTS messages (
    ts TEXT, performative TEXT, sender TEXT, receiver TEXT, content TEXT
);
"""


class Database:
    def __init__(self, path: str | Path | None = None):
        path = str(path or CONFIG.db_path)
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        # ترقية قواعد الإصدارات السابقة مع الاحتفاظ بالسجل القديم.
        with self.atomic():
            for table, columns in {
                "fetch_log": {"status": "TEXT DEFAULT 'unknown'", "error": "TEXT",
                              "elapsed_ms": "INTEGER", "new_count": "INTEGER", "updated_count": "INTEGER"},
                "articles": {"collected_run": "INTEGER", "origin": "TEXT DEFAULT ''",
                             "ignored": "INTEGER DEFAULT 0"},
            }.items():
                existing = {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}
                for name, sql_type in columns.items():
                    if name not in existing:
                        self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")

    @contextmanager
    def atomic(self):
        """A savepoint also works for agents used outside a coordinator cycle."""
        self.conn.execute("SAVEPOINT madar")
        try:
            yield
            self.conn.execute("RELEASE madar")
        except BaseException:
            self.conn.execute("ROLLBACK TO madar")
            self.conn.execute("RELEASE madar")
            raise

    def reader(self):
        """A second connection sees the last complete cycle during network I/O."""
        if self.path == ":memory:":
            return self
        reader = Database(self.path)
        reader.conn.execute("PRAGMA query_only=ON")
        return reader

    # ---------- المصادر ----------
    def save_source(self, s: Source) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,?,?)",
            (s.id, s.name, s.url, s.agency, s.category, s.cost, s.reliability),
        )

    def get_sources(self) -> list[Source]:
        rows = self.conn.execute("SELECT * FROM sources ORDER BY id").fetchall()
        return [Source(**dict(r)) for r in rows]

    def update_reliability(self, source_id: str, value: float) -> None:
        self.conn.execute("UPDATE sources SET reliability=? WHERE id=?", (value, source_id))

    # ---------- الأخبار ----------
    def has_article(self, article_id: str) -> bool:
        r = self.conn.execute("SELECT 1 FROM articles WHERE id=?", (article_id,)).fetchone()
        return r is not None

    def save_article(self, a: Article) -> bool:
        """يرجّع True لو الخبر جديد، False لو موجود (يمنع تكرار المعالجة)."""
        if self.has_article(a.id):
            return False
        self.conn.execute(
            """INSERT INTO articles
               (id,source_id,agency,title,text,url,published_at,category,keywords,event_id,collected_run,origin,ignored)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (a.id, a.source_id, a.agency, a.title, a.text, a.url,
             a.published_at, a.category, json.dumps(a.keywords, ensure_ascii=False), a.event_id,
             a.collected_run, a.origin, a.ignored),
        )
        return True

    def ingest(self, a: Article) -> str:
        """Only a change from the original feed can revise an existing article."""
        old = self.conn.execute("SELECT * FROM articles WHERE id=?", (a.id,)).fetchone()
        if not old:
            self.save_article(a)
            return "new"
        if (old["source_id"] != a.source_id or
                (old["title"], old["text"], old["origin"]) == (a.title, a.text, a.origin)):
            return "duplicate"
        with self.atomic():
            self.conn.execute("INSERT INTO article_versions VALUES (?,?,?,?)",
                              (a.id, old["title"], old["text"], now_iso()))
            self.conn.execute(
                """UPDATE articles SET title=?, text=?, origin=?, category=?, keywords='[]',
                   event_id=NULL, ignored=0, collected_run=? WHERE id=?""",
                (a.title, a.text, a.origin, a.category, a.collected_run, a.id))
        return "updated"

    def update_article(self, a: Article) -> None:
        self.conn.execute(
            "UPDATE articles SET category=?, keywords=?, event_id=?, ignored=? WHERE id=?",
            (a.category, json.dumps(a.keywords, ensure_ascii=False), a.event_id, a.ignored, a.id),
        )

    def get_articles(self, only_unprocessed: bool = False) -> list[Article]:
        sql = "SELECT * FROM articles"
        if only_unprocessed:
            sql += " WHERE event_id IS NULL AND ignored=0"
        out = []
        for r in self.conn.execute(sql + " ORDER BY published_at").fetchall():
            d = dict(r)
            d["keywords"] = json.loads(d["keywords"] or "[]")
            out.append(Article(**d))
        return out

    # ---------- الأحداث والأدلة ----------
    def delete_event(self, event_id: str) -> None:
        self.conn.execute("DELETE FROM evidence WHERE event_id=?", (event_id,))
        self.conn.execute("DELETE FROM events WHERE id=?", (event_id,))

    def save_event(self, e: Event) -> None:
        with self.atomic():
            self._save_event(e)

    def _save_event(self, e: Event) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?,?,?,?)",
            (e.id, e.title, e.claim, e.category, e.status.value, e.support_score,
             e.independent_sources, e.updated_at, json.dumps(e.article_ids)),
        )
        self.conn.execute("DELETE FROM evidence WHERE event_id=?", (e.id,))
        for ev in e.evidence:
            self.conn.execute(
                "INSERT INTO evidence VALUES (?,?,?,?,?,?,?)",
                (e.id, ev.article_id, ev.source_id, ev.agency, ev.stance.value, ev.snippet, ev.url),
            )

    def _row_to_event(self, r: sqlite3.Row, include_evidence=True) -> Event:
        d = dict(r)
        evs = (self.conn.execute("SELECT * FROM evidence WHERE event_id=?", (d["id"],)).fetchall()
               if include_evidence else [])
        evidence = [
            Evidence(x["article_id"], x["source_id"], x["agency"],
                     Stance(x["stance"]), x["snippet"], x["url"])
            for x in evs
        ]
        d["status"] = Status(d["status"])
        d["article_ids"] = json.loads(d["article_ids"] or "[]")
        return Event(**d, evidence=evidence)

    def get_event(self, event_id: str) -> Event | None:
        r = self.conn.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
        return self._row_to_event(r) if r else None

    def search_events(self, q: str = "", category: str = "", status: str = "", *,
                      include_evidence=True) -> list[Event]:
        sql, args = "SELECT * FROM events WHERE 1=1", []
        if q:
            sql += " AND (title LIKE ? OR claim LIKE ?)"
            args += [f"%{q}%", f"%{q}%"]
        if category:
            sql += " AND category=?"
            args.append(category)
        if status:
            sql += " AND status=?"
            args.append(status)
        sql += " ORDER BY updated_at DESC"
        return [self._row_to_event(r, include_evidence) for r in self.conn.execute(sql, args).fetchall()]

    # ---------- سجل التجارب والرسائل ----------
    def next_run_id(self) -> int:
        row = self.conn.execute("""
            SELECT MAX(COALESCE((SELECT MAX(id) FROM runs),0),
                       COALESCE((SELECT MAX(run_id) FROM fetch_log),0)) + 1""").fetchone()
        return int(row[0])

    def start_run(self, budget: int, trigger: str) -> int:
        run_id = self.next_run_id()
        self.conn.execute("INSERT INTO runs(id,started_at,state,trigger,budget) VALUES(?,?,?,?,?)",
                          (run_id, now_iso(), "running", trigger, budget))
        return run_id

    def finish_run(self, run_id: int, state: str, summary: dict) -> None:
        self.conn.execute("UPDATE runs SET finished_at=?,state=?,summary=? WHERE id=?",
                          (now_iso(), state, json.dumps(summary, ensure_ascii=False), run_id))

    def latest_run(self) -> dict | None:
        row = self.conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        if row:
            return {**dict(row), "summary": json.loads(row["summary"] or "{}")}

    def log_fetch(self, run_id: int, source_id: str, fetched: int, useful: int, *,
                  status: str = "unknown", error: str | None = None, elapsed_ms: int = 0,
                  new_count: int = 0, updated_count: int = 0) -> None:
        self.conn.execute("""INSERT INTO fetch_log
            (run_id,source_id,fetched,useful,status,error,elapsed_ms,new_count,updated_count)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (run_id, source_id, fetched, useful, status, error, elapsed_ms, new_count, updated_count))

    def feed_summary(self):
        """Aggregate the log in SQLite, including only the current streak of each outcome."""
        return self.conn.execute("""
            WITH attempts AS (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY source_id ORDER BY run_id DESC, rowid DESC) AS n
                FROM fetch_log
            )
            SELECT source_id, COUNT(*) AS attempts, SUM(fetched>0) AS readable,
                   SUM(fetched) AS fetched, SUM(useful) AS useful,
                   COALESCE(MIN(CASE WHEN status NOT IN ('failed','invalid','rejected')
                                     THEN n-1 END), COUNT(*)) AS failures,
                   COALESCE(MIN(CASE WHEN status!='empty' THEN n-1 END), COUNT(*)) AS empty,
                   MAX(run_id) AS last_run, MAX(CASE WHEN n=1 THEN status END) AS last_status,
                   MAX(CASE WHEN n=1 THEN error END) AS last_error,
                   MAX(CASE WHEN n=1 THEN elapsed_ms END) AS elapsed_ms
            FROM attempts GROUP BY source_id""")

    def get_fetch_log(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM fetch_log ORDER BY run_id").fetchall()]

    def log_message(self, ts: str, performative: str, sender: str, receiver: str, content: dict) -> None:
        self.conn.execute(
            "INSERT INTO messages VALUES (?,?,?,?,?)",
            (ts, performative, sender, receiver, json.dumps(content, ensure_ascii=False, default=str)),
        )

    def get_messages(self, limit: int = 100) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM messages ORDER BY rowid DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        self.conn.close()


def seed_sources(db: Database, path: str | Path | None = None) -> int:
    """Refresh feed metadata without replacing an existing editorial rating."""
    data = json.loads(Path(path or CONFIG.sources_file).read_text(encoding="utf-8"))
    existing = {s.id: s for s in db.get_sources()}
    added = 0
    with db.atomic():
        for item in data:
            source = Source(**item)
            if source.cost <= 0:
                raise ValueError("Source cost must be positive")
            old = existing.get(source.id)
            if old:
                source.reliability = old.reliability
            else:
                added += 1
            if source != old:
                db.save_source(source)
    return added


def update_useful(db: Database, run_id: int, source_id: str, useful: int) -> None:
    db.conn.execute("UPDATE fetch_log SET useful=MIN(?,fetched) WHERE run_id=? AND source_id=?",
                    (useful, run_id, source_id))
