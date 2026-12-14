"""Agent 1: Coordinator — ينسّق الدورة كاملة بين الـ agents:
   اختيار المصادر (ACO) ← جلب ← NLP ← تحقق ← تحديث التاريخ اللي ACO بيتعلم منه.
الـ Coordinator ما بيعملش شغل الـ agents التانية، بس بيبعتلهم رسائل ويجمّع النتايج."""
from __future__ import annotations

from collections import Counter

from ..bus import MessageBus
from ..config import CONFIG
from ..database import Database, update_useful
from ..models import Message, Stance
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
        "actuators": "توزيع الميزانية وطلب تغطية إضافية وتحديث عائد المصادر",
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

    def run_cycle(self, budget: int | None = None, seed: int | None = None, *, trigger="manual") -> dict:
        budget = CONFIG.budget if budget is None else budget
        seed = CONFIG.seed if seed is None else seed
        if budget < 1:
            raise ValueError("budget must be positive")
        run_id = self.db.start_run(budget, trigger)
        try:
            with self.db.atomic():
                result = self._collect_rounds(run_id, budget, seed)
                state = "complete" if result["selected"] else "no_sources"
                self.db.finish_run(run_id, state, result)
            return result
        except Exception as exc:
            self.db.finish_run(run_id, "failed", {"error": type(exc).__name__})
            raise

    def _collect_rounds(self, run_id, budget, seed):
        sources = self.db.get_sources()
        costs = {s.id: s.cost for s in sources}
        # Reserve only when there is a choice, and keep every affordable feed
        # eligible for the first round (including recovery probes).
        max_cost = max((s.cost for s in sources if s.cost <= budget), default=0)
        reserve = 0
        if len({s.agency for s in sources}) > 1 and sum(s.cost for s in sources) > budget:
            reserve = min(CONFIG.followup_budget, budget // 2, budget - max_cost)
        selected, per_source, statuses, requests, rounds = [], {}, {}, {}, []
        spent = new = updated = ignored = 0
        for step in range(CONFIG.max_reverify_rounds + 1):
            available = budget - spent
            if step and (not requests or not available):
                break
            question = {"task": "select-sources", "run_id": run_id, "seed": seed + step,
                        "budget": available if step else available - reserve,
                        "exclude": selected.copy()}
            if step:
                question["requests"] = list(requests.values())
            choice = self.ask("source_selector", question)
            ids = choice["selected"]
            if not ids:
                break
            cost = sum(costs[sid] for sid in ids)
            if cost > question["budget"] or set(ids).intersection(selected) or len(set(ids)) != len(ids):
                raise ValueError("invalid selection from source_selector")
            spent += cost
            selected.extend(ids)
            col = self.ask("collector", {"task": "collect", "sources": ids, "run_id": run_id}, "achieve")
            per_source.update(col["per_source"])
            new += len(col["new_articles"])
            updated += len(col["updated_articles"])
            nlp = self.ask("nlp", {"task": "process", "run_id": run_id}, "achieve")
            ignored += nlp["ignored"]
            ver = self.ask("verification", {"task": "verify", "events": nlp["events"],
                                            "run_id": run_id}, "achieve")
            rounds.append({"selected": ids, "cost": cost, "utility": choice["utility"],
                           "requested_events": list(requests), "probe": choice.get("probe"),
                           "exploration": choice.get("exploration")})
            statuses.update(ver["statuses"])
            for eid in nlp["events"]:
                requests.pop(eid, None)
            requests.update({r["event_id"]: r for r in ver["requests"]})

        useful = self._update_history(run_id)
        return {"run_id": run_id, "selected": selected, "cost": spent, "budget": budget, "seed": seed,
                "aco_utility": rounds[0]["utility"] if rounds else 0, "rounds": rounds,
                "new_articles": new, "updated_articles": updated, "ignored": ignored,
                "per_source": per_source, "events_touched": len(statuses),
                "statuses": dict(Counter(statuses.values())), "useful": useful}

    def _update_history(self, run_id: int) -> dict[str, int]:
        # Credit each article once, including the first report when another
        # origin corroborates or challenges it in a later cycle.
        rows = self.db.conn.execute("""
            SELECT a.collected_run, a.source_id, COUNT(*) AS useful
            FROM articles a
            JOIN events e ON e.id=a.event_id
            JOIN evidence v ON v.event_id=e.id AND v.article_id=a.id
            WHERE a.collected_run IS NOT NULL AND e.independent_sources>=? AND v.stance!=?
            GROUP BY a.collected_run, a.source_id""",
            (CONFIG.min_independent_sources, Stance.NEUTRAL.value)).fetchall()
        counts = {(r["collected_run"], r["source_id"]): r["useful"] for r in rows}
        for row in self.db.get_fetch_log():
            key = (row["run_id"], row["source_id"])
            if row["status"] != "unknown" and row["useful"] != counts.get(key, 0):
                update_useful(self.db, *key, counts.get(key, 0))
        return {sid: n for (rid, sid), n in counts.items() if rid == run_id}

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
