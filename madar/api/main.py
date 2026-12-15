"""الـ API (FastAPI): بيعرض بيانات النظام للواجهة، وبيشغّل الدورات.
مفيش منطق هنا، كل الشغل بيتعمل في الـ agents، والـ API بس بيسأل ويعرض."""
from __future__ import annotations

import json
import threading
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..agents.coordinator import build_system
from ..agents.evaluation import EvaluationAgent
from ..agents.source_selector import (
    baseline_greedy, baseline_random, baseline_top_reliability,
    estimate_values, optimal, utility, SourceSelectorAgent, FeedHistory,
)
from ..bus import MessageBus
from ..collection import CollectionService, CollectionBusy
from ..config import CONFIG
from ..database import Database, seed_sources
from ..models import Event, Source

FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
STATUSES = ["Verified", "Unverified", "Disputed"]


def event_card(e: Event) -> dict:
    """بطاقة الحدث في قائمة النتايج."""
    return {"id": e.id, "title": e.title, "category": e.category, "status": e.status.value,
            "support_score": e.support_score, "independent_sources": e.independent_sources,
            "articles": len(e.article_ids), "updated_at": e.updated_at}


def event_detail(e: Event, sources: dict[str, Source]) -> dict:
    """صفحة الحدث: الادعاء والحالة والأدلة (موقف + مقتطف + رابط المصدر)."""
    d = event_card(e)
    d["claim"] = e.claim
    d["evidence"] = [
        {"stance": ev.stance.value, "agency": ev.agency,
         "source": sources[ev.source_id].name if ev.source_id in sources else ev.source_id,
         "snippet": ev.snippet, "url": ev.url}
        for ev in e.evidence
    ]
    return d


class CollectionSettings(BaseModel):
    enabled: bool
    interval_minutes: int = Field(default=CONFIG.automatic_interval_minutes, ge=1, le=1440, strict=True)
    budget: int = Field(default=CONFIG.budget, ge=1, le=100, strict=True)


def aco_report(selector, budget: int | None, seed: int | None, alpha=None, beta=None) -> dict:
    """نتيجة ACO الحالية + مقارنتها بالـ baselines والحل الأمثل (نفس دالة الجودة)."""
    history = selector.history()
    res = selector.select(budget, seed, alpha=alpha, beta=beta, probe=False, history=history)
    sources = selector.eligible(selector.db.next_run_id(), history)
    by_id = {s.id: s for s in sources}
    est = estimate_values(sources, history)
    b = res["budget"]
    picks = {
        "random": baseline_random(sources, est, b, res["params"]["seed"]),
        "greedy": baseline_greedy(sources, est, b),
        "top_reliability": baseline_top_reliability(sources, est, b),
    }
    _, best_u = optimal(sources, est, b, by_id)
    res["baselines"] = {k: {"selected": v, "utility": round(utility(v, by_id, est), 4)} for k, v in picks.items()}
    res["optimal_utility"] = round(best_u, 4) if best_u is not None else None
    res["optimal_skipped"] = ("عدد المجموعات يتجاوز حد البحث الشامل. تستمر المقارنات الأخرى."
                              if best_u is None else None)
    return res


def create_app(db: Database | None = None, mode: str = "demo", sources_path=None) -> FastAPI:
    """mode = demo (بيانات تجريبية) أو live (RSS حقيقي). الوضع بيظهر في الواجهة عشان ما يحصلش لبس."""
    own_db = db is None
    writer = db or Database(CONFIG.live_db_path if mode == "live" else CONFIG.db_path)
    system = build_system(writer)
    seed_sources(writer, sources_path or (CONFIG.live_sources_file if mode == "live" else CONFIG.sources_file))
    evaluation = EvaluationAgent(system["bus"], writer)
    lock = threading.RLock()
    db = writer.reader()
    selector = SourceSelectorAgent(MessageBus(), db)
    service = CollectionService(system["coordinator"], lock if db is writer else None)
    evaluation_lock = threading.Lock()
    cache: dict = {}

    @asynccontextmanager
    async def lifespan(app):
        service.start()
        try:
            yield
        finally:
            service.stop()
            if db is not writer:
                db.close()
            if own_db:
                writer.close()

    app = FastAPI(title="Madar News API", description="مدار: الأخبار في سياقها", lifespan=lifespan)
    app.state.collection = service

    # ---------------- الأحداث ----------------
    @app.get("/api/events")
    def list_events(q: str = "", category: str = "", status: str = ""):
        with lock, db.atomic():
            return [event_card(e) for e in db.search_events(q, category, status, include_evidence=False)]

    @app.get("/api/events/{event_id}")
    def get_event(event_id: str):
        with lock, db.atomic():
            e = db.get_event(event_id)
            if e is None:
                raise HTTPException(status_code=404, detail="event not found")
            return event_detail(e, {s.id: s for s in db.get_sources()})

    @app.get("/api/categories")
    def categories():
        with lock, db.atomic():
            return [dict(r) for r in db.conn.execute(
                "SELECT category AS name, COUNT(*) AS count FROM events GROUP BY category ORDER BY category")]

    @app.get("/api/stats")
    def stats():
        with lock, db.atomic():
            by_status = dict(db.conn.execute("SELECT status, COUNT(*) FROM events GROUP BY status"))
            articles = db.conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            return {"mode": mode, "events": sum(by_status.values()), "articles": articles,
                    "sources": len(db.get_sources()), "cycles": db.next_run_id() - 1,
                    "by_status": {s: by_status.get(s, 0) for s in STATUSES}}

    # ---------------- التشغيل ----------------
    @app.post("/api/cycle")
    def run_cycle(budget: int | None = Query(None, ge=1, le=100), seed: int | None = Query(None, ge=0)):
        try:
            return service.manual(budget, seed)
        except CollectionBusy as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/collection")
    def collection_status():
        return service.status()

    @app.put("/api/collection")
    def configure_collection(settings: CollectionSettings):
        return service.configure(settings.enabled, settings.interval_minutes, settings.budget)

    @app.post("/api/reset")
    def reset():
        try:
            service.reset()
            return {"ok": True}
        except CollectionBusy as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    # ---------------- المراقبة والتحليل ----------------
    @app.get("/api/sources")
    def sources():
        with lock, db.atomic():
            history = selector.history()
            next_run = db.next_run_id()
            result = []
            for s in db.get_sources():
                h = history.get(s.id, FeedHistory())
                result.append({**asdict(s), **asdict(h), "availability": round(h.availability, 4),
                               "usefulness": round(h.usefulness, 4), "score": round(h.score, 4),
                               "retry_at": h.retry_at or None, "paused": h.retry_at > next_run})
            return result

    @app.get("/api/aco")
    def aco(budget: int | None = Query(None, ge=1, le=100), seed: int | None = Query(None, ge=0),
            alpha: float | None = Query(None, ge=0, le=5), beta: float | None = Query(None, ge=0, le=5)):
        with lock, db.atomic():
            return aco_report(selector, budget, seed, alpha, beta)

    @app.get("/api/evaluation")
    def get_evaluation(refresh: bool = False):
        with evaluation_lock:
            if refresh or "evaluation" not in cache:
                cache["evaluation"] = evaluation.evaluate(save=False)
            return cache["evaluation"]

    @app.get("/api/messages")
    def messages(limit: int = Query(50, ge=1, le=500)):
        with lock, db.atomic():
            rows = db.get_messages(limit)
            for r in rows:
                r["content"] = json.loads(r["content"])
            return rows

    @app.get("/api/agents")
    def agents():
        order = ["coordinator", "selector", "collector", "nlp", "verification"]
        out = [system[k].describe() for k in order] + [evaluation.describe()]
        return out

    # ---------------- الواجهة (React بعد npm run build) ----------------
    if (FRONTEND_DIST / "assets").exists():
        app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

    @app.get("/")
    def home():
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(str(index))
        return {"message": "Madar News API. الواجهة لسه ما اتبنتش: شغّل npm run build داخل فولدر frontend", "docs": "/docs"}

    return app
