"""One scheduler per application. Manual and timed cycles share the same writer."""
from __future__ import annotations

import logging
import threading
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from time import monotonic

from .config import CONFIG

log = logging.getLogger(__name__)


class CollectionBusy(Exception):
    pass


class CollectionService:
    def __init__(self, coordinator, read_lock=None, clock=monotonic):
        self.coordinator = coordinator
        self.db = coordinator.db
        self._condition = threading.Condition()
        self._read_lock = read_lock or nullcontext()
        self._clock = clock
        self._thread = None
        self._stopping = False
        self._running = False
        self._dirty = False
        self._trigger = None
        self._deadline = None
        row = self.db.conn.execute("SELECT * FROM collection_settings WHERE id=1").fetchone()
        self.enabled = bool(row and row["enabled"])
        self.interval_minutes = row["interval_minutes"] if row else CONFIG.automatic_interval_minutes
        self.budget = row["budget"] if row else CONFIG.budget
        self.last = self.db.latest_run()
        if self.last and self.last["state"] == "running":
            self.db.finish_run(self.last["id"], "failed", {"error": "interrupted"})
            self.last = self.db.latest_run()
        if self.enabled:
            delay = 0
            if self.last and self.last["finished_at"]:
                finished = datetime.fromisoformat(self.last["finished_at"])
                delay = max(0, self.interval_minutes * 60 - (datetime.now(timezone.utc) - finished).total_seconds())
            self._deadline = self._clock() + delay

    def start(self):
        with self._condition:
            if self._thread and self._thread.is_alive():
                return
            self._stopping = False
            self._thread = threading.Thread(target=self._loop, name="madar-collection", daemon=True)
            self._thread.start()

    def stop(self):
        with self._condition:
            self._stopping = True
            self._condition.notify_all()
        if self._thread:
            self._thread.join()

    def status(self):
        with self._condition:
            next_at = None
            if self.enabled and self._deadline is not None and not self._running:
                delay = max(0, self._deadline - self._clock())
                next_at = (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat(timespec="seconds")
            return {"enabled": self.enabled, "interval_minutes": self.interval_minutes,
                    "budget": self.budget, "running": self._running, "trigger": self._trigger,
                    "next_run_at": next_at, "last_run": self.last, "pending_save": self._dirty}

    def _save_settings(self):
        self.db.conn.execute("INSERT OR REPLACE INTO collection_settings VALUES(1,?,?,?)",
                             (self.enabled, self.interval_minutes, self.budget))
        self._dirty = False

    def configure(self, enabled, interval_minutes, budget):
        with self._condition:
            changed = self.interval_minutes != interval_minutes
            if not enabled:
                self._deadline = None
            elif not self.enabled:
                self._deadline = self._clock()  # collect immediately on explicit enable
            elif changed:
                self._deadline = self._clock() + interval_minutes * 60
            self.enabled, self.interval_minutes, self.budget = enabled, interval_minutes, budget
            # A stop during a slow fetch must return immediately. Finish the current
            # transaction before persisting the new settings on the same connection.
            self._dirty = True
            if not self._running:
                with self._read_lock:
                    self._save_settings()
            self._condition.notify_all()
            return self.status()

    def _claim(self, trigger):
        if self._running or self._stopping:
            raise CollectionBusy("هناك دورة جلب قيد التنفيذ")
        self._running = True
        self._trigger = trigger
        self._deadline = None

    def manual(self, budget=None, seed=None):
        with self._condition:
            self._claim("manual")
        return self._execute(budget, seed)

    def _execute(self, budget, seed):
        try:
            with self._read_lock:
                return self.coordinator.run_cycle(budget, seed, trigger=self._trigger)
        finally:
            with self._condition:
                self._running, self._trigger = False, None
                if self.enabled:
                    self._deadline = self._clock() + self.interval_minutes * 60
                self._condition.notify_all()
                with self._read_lock:
                    self.last = self.db.latest_run()
                    if self._dirty:
                        self._save_settings()

    def _loop(self):
        while True:
            with self._condition:
                if self._stopping:
                    return
                if self._running or not self.enabled or self._deadline is None:
                    self._condition.wait()
                    continue
                delay = self._deadline - self._clock()
                if delay > 0:
                    self._condition.wait(delay)
                    continue
                self._claim("automatic")
                budget = self.budget
            try:
                self._execute(budget, None)
            except Exception:
                log.exception("Automatic collection failed. The next interval remains scheduled.")

    def reset(self):
        with self._condition:
            if self._running or self.enabled:
                raise CollectionBusy("أوقف الجلب التلقائي وانتظر انتهاء الدورة قبل المسح")
            with self._read_lock, self.db.atomic():
                for table in ("articles", "article_versions", "events", "evidence", "fetch_log", "messages", "runs"):
                    self.db.conn.execute(f"DELETE FROM {table}")
            self.coordinator.bus.history.clear()
            self.last = None
