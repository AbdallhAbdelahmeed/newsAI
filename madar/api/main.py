"""الـ API (FastAPI): بيعرض بيانات النظام للواجهة، وبيشغّل الدورات.
مفيش منطق هنا، كل الشغل بيتعمل في الـ agents، والـ API بس بيسأل ويعرض."""
from __future__ import annotations

import json
import threading
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..agents.coordinator import build_system
from ..agents.evaluation import EvaluationAgent
from ..agents.source_selector import (
    baseline_greedy, baseline_random, baseline_top_reliability,
    estimate_values, optimal, utility,
)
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


def aco_report(selector, budget: int | None, seed: int | None) -> dict:
    """نتيجة ACO الحالية + مقارنتها بالـ baselines والحل الأمثل (نفس دالة الجودة)."""
    res = selector.select(budget, seed)
    sources = selector.db.get_sources()
    by_id = {s.id: s for s in sources}
    est = estimate_values(sources, selector.history())
    b = res["budget"]
    picks = {
        "random": baseline_random(sources, est, b, 0),
        "greedy": baseline_greedy(sources, est, b),
        "top_reliability": baseline_top_reliability(sources, est, b),
    }
    _, best_u = optimal(sources, est, b, by_id)
    res["baselines"] = {k: {"selected": v, "utility": round(utility(v, by_id, est), 4)} for k, v in picks.items()}
    res["optimal_utility"] = round(best_u, 4)
    return res


def create_app(db: Database | None = None, mode: str = "demo", sources_path=None) -> FastAPI:
    """mode = demo (بيانات تجريبية) أو live (RSS حقيقي). الوضع بيظهر في الواجهة عشان ما يحصلش لبس."""
    system = build_system(db or Database())
    db = system["db"]
    seed_sources(db, sources_path)
    evaluation = EvaluationAgent(system["bus"], db)
    lock = threading.RLock()          # اتصال SQLite واحد مشترك: نخلي الطلبات تتنفذ واحد ورا التاني
    cache: dict = {}

    app = FastAPI(title="Madar News API", description="مدار: الأخبار في سياقها")

    # ---------------- الأحداث ----------------
    @app.get("/api/events")
    def list_events(q: str = "", category: str = "", status: str = ""):
        with lock:
            return [event_card(e) for e in db.search_events(q, category, status)]

    @app.get("/api/events/{event_id}")
    def get_event(event_id: str):
        with lock:
            e = db.get_event(event_id)
            if e is None:
                raise HTTPException(status_code=404, detail="event not found")
            return event_detail(e, {s.id: s for s in db.get_sources()})

    @app.get("/api/categories")
    def categories():
        with lock:
            counts = Counter(e.category for e in db.search_events())
            return [{"name": k, "count": v} for k, v in sorted(counts.items())]

    @app.get("/api/stats")
    def stats():
        with lock:
            events = db.search_events()
            by_status = Counter(e.status.value for e in events)
            return {"mode": mode, "events": len(events), "articles": len(db.get_articles()),
                    "sources": len(db.get_sources()), "cycles": db.next_run_id() - 1,
                    "by_status": {s: by_status.get(s, 0) for s in STATUSES}}

    # ---------------- التشغيل ----------------
    @app.post("/api/cycle")
    def run_cycle(budget: int = 0, seed: int = -1):
        with lock:
            cache.clear()
            return system["coordinator"].run_cycle(budget or None, seed if seed >= 0 else None)

    @app.post("/api/reset")
    def reset():
        with lock:
            for table in ("articles", "events", "evidence", "fetch_log", "messages"):
                db.conn.execute(f"DELETE FROM {table}")
            db.conn.commit()
            cache.clear()
            return {"ok": True}

    # ---------------- المراقبة والتحليل ----------------
    @app.get("/api/sources")
    def sources():
        with lock:
            history = system["selector"].history()
            return [{**asdict(s), "fetched": history.get(s.id, (0, 0))[0], "useful": history.get(s.id, (0, 0))[1]}
                    for s in db.get_sources()]

    @app.get("/api/aco")
    def aco(budget: int = 0, seed: int = -1):
        with lock:
            return aco_report(system["selector"], budget or None, seed if seed >= 0 else None)

    @app.get("/api/evaluation")
    def get_evaluation(refresh: bool = False):
        with lock:
            if refresh or "evaluation" not in cache:
                cache["evaluation"] = evaluation.evaluate(save=False)
            return cache["evaluation"]

    @app.get("/api/messages")
    def messages(limit: int = 50):
        with lock:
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
