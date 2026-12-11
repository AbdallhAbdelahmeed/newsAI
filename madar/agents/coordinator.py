"""Agent 1: Coordinator — ينسّق الدورة كاملة بين الـ agents:
   اختيار المصادر (ACO) ← جلب ← NLP ← تحقق ← تحديث التاريخ اللي ACO بيتعلم منه.
الـ Coordinator ما بيعملش شغل الـ agents التانية، بس بيبعتلهم رسائل ويجمّع النتايج."""
from __future__ import annotations

from collections import Counter

from ..bus import MessageBus
from ..config import CONFIG
from ..database import Database, update_useful
from ..models import Message
from .base import BaseAgent
from .collector import CollectorAgent
from .nlp_agent import NLPAgent
from .source_selector import SourceSelectorAgent
from .verification import VerificationAgent


class CoordinatorAgent(BaseAgent):
    name = "coordinator"
    agent_type = "goal-based"
    peas = {
        "performance": "دورة كاملة بدون تكرار معالجة، داخل الميزانية، وأحداث متحقق منها",
        "environment": "باقي الـ agents وقاعدة البيانات وسجل الجلب",
        "actuators": "رسائل KQML (ask-one / achieve) للـ agents وتحديث تاريخ الجلب",
        "sensors": "ردود الـ agents (المصادر المختارة، الأخبار الجديدة، الأحداث، الحالات)",
    }
    odesda = {
        "observable": "جزئي: يعرف نتايج الـ agents بس مش داخلها",
        "deterministic": "شبه حتمي: ACO بـ seed ثابت، والباقي حتمي",
        "episodic": "تتابعي: كل دورة بتغيّر تقدير المصادر للدورة اللي بعدها",
        "static": "ديناميكي: أخبار ومصادر بتتغير بين الدورات",
        "discrete": "متقطع: دورات وخطوات محددة",
        "agents": "multi-agent: يدير 4 agents ويتواصل معاهم",
    }

    def run_cycle(self, budget: int | None = None, seed: int | None = None) -> dict:
        run_id = self.db.next_run_id()

        # 1) اختيار المصادر (ACO)
        sel = self.ask("source_selector", {"task": "select-sources", "budget": budget, "seed": seed})
        # 2) الجلب
        col = self.ask("collector", {"task": "collect", "sources": sel["selected"], "run_id": run_id},
                       performative="achieve")
        # 3) معالجة اللغة وتجميع الأحداث
        nlp = self.ask("nlp", {"task": "process"}, performative="achieve")
        # 4) التحقق من الأحداث اللي اتغيرت
        ver = self.ask("verification", {"task": "verify", "events": nlp["events"]}, performative="achieve")

        # 5) تحديث التاريخ: الخبر "مفيد" لو دخل في حدث فيه وكالتين مستقلتين على الأقل
        useful = self._update_history(run_id, col["new_articles"])

        return {
            "run_id": run_id,
            "selected": sel["selected"],
            "cost": sel["cost"],
            "budget": sel["budget"],
            "aco_utility": sel["utility"],
            "new_articles": len(col["new_articles"]),
            "per_source": col["per_source"],
            "events_touched": len(nlp["events"]),
            "statuses": dict(Counter(ver["statuses"].values())),
            "useful": useful,
        }

    def _update_history(self, run_id: int, new_article_ids: list[str]) -> dict[str, int]:
        by_id = {a.id: a for a in self.db.get_articles()}
        events = {e.id: e for e in self.db.search_events()}
        useful: dict[str, int] = {}
        for aid in new_article_ids:
            art = by_id[aid]
            ev = events.get(art.event_id)
            if ev and ev.independent_sources >= CONFIG.min_independent_sources:
                useful[art.source_id] = useful.get(art.source_id, 0) + 1
        for row in self.db.get_fetch_log():
            if row["run_id"] == run_id:
                update_useful(self.db, run_id, row["source_id"], useful.get(row["source_id"], 0))
        return useful

    def handle(self, msg: Message) -> dict | None:
        if msg.content.get("task") == "run-cycle":
            return self.run_cycle(msg.content.get("budget"), msg.content.get("seed"))
        return {"error": f"unknown task: {msg.content.get('task')}"}


def build_system(db: Database | None = None) -> dict:
    """يركّب النظام كله: قاعدة البيانات + القناة + الـ agents."""
    db = db or Database()
    bus = MessageBus(db)
    return {
        "db": db,
        "bus": bus,
        "selector": SourceSelectorAgent(bus, db),
        "collector": CollectorAgent(bus, db),
        "nlp": NLPAgent(bus, db),
        "verification": VerificationAgent(bus, db),
        "coordinator": CoordinatorAgent(bus, db),
    }