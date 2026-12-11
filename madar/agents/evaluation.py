"""Agent 6: Evaluation — يقيس أداء النظام بأرقام فعلية، من غير ما يلمس بيانات النظام الأساسي.

تجربتين:
  1) مقارنة طرق اختيار المصادر (ACO مقابل baselines) على نفس التسجيل (الأخبار التجريبية)
     بعدد دورات ثابت. كل طريقة بتبدأ من صفر وماتشوفش أي حاجة من المستقبل: بتتعلم من تاريخ دوراتها بس.
  2) دقة التحقق: مقارنة الحالة اللي طلعت بالحالة الحقيقية (truth) في البيانات التجريبية.
النتايج بتتعرض زي ما هي حتى لو ACO ما كسبش، ومعاملات كل تجربة بتتحفظ مع النتيجة.
"""
from __future__ import annotations

import json
import statistics
from dataclasses import asdict
from pathlib import Path

from ..config import CONFIG
from ..database import Database, seed_sources
from ..demo_data import STORIES, truth
from ..models import Message, now_iso
from .base import BaseAgent
from .coordinator import build_system
from .source_selector import (
    baseline_greedy, baseline_random, baseline_top_reliability,
    estimate_values, total_cost, utility,
)

STRATEGIES = ["aco", "random", "greedy", "top_reliability"]
STORY_OF = {(s, t): st["id"] for st in STORIES for s, t, _ in st["articles"]}


def _history(db: Database) -> dict[str, tuple[int, int]]:
    agg: dict[str, list[int]] = {}
    for row in db.get_fetch_log():
        a = agg.setdefault(row["source_id"], [0, 0])
        a[0] += row["fetched"]
        a[1] += row["useful"]
    return {k: (v[0], v[1]) for k, v in agg.items()}


def _baseline_handler(db: Database, name: str):
    """بيحل محل الـ Source Selector على الـ bus عشان نجرّب baseline بدل ACO."""
    def handler(msg: Message) -> dict:
        budget = msg.content.get("budget") or CONFIG.budget
        sources = db.get_sources()
        by_id = {s.id: s for s in sources}
        est = estimate_values(sources, _history(db))
        if name == "random":
            sel = baseline_random(sources, est, budget, msg.content.get("seed") or 0)
        elif name == "greedy":
            sel = baseline_greedy(sources, est, budget)
        else:
            sel = baseline_top_reliability(sources, est, budget)
        return {"selected": sel, "cost": total_cost(sel, by_id), "budget": budget,
                "utility": round(utility(sel, by_id, est), 4)}
    return handler


def _story_status(db: Database) -> dict[str, str]:
    """القصة ← الحالة اللي النظام وصلها (للأحداث اللي اتكونت بس)."""
    by_id = {a.id: a for a in db.get_articles()}
    out = {}
    for e in db.search_events():
        a = by_id[e.article_ids[0]]
        out[STORY_OF[(a.source_id, a.title)]] = e.status.value
    return out


class EvaluationAgent(BaseAgent):
    name = "evaluation"
    agent_type = "learning"
    peas = {
        "performance": "مقارنة عادلة وقابلة للتكرار، وأرقام فعلية بدون انتقاء للنتايج",
        "environment": "تسجيل الأخبار التجريبية ونتايج دورات النظام",
        "actuators": "تقرير مقارنة محفوظ مع معاملات التجربة",
        "sensors": "الأحداث والحالات الناتجة والحالة الحقيقية (truth)",
    }
    odesda = {
        "observable": "كلي: التسجيل كله معروف وحالته الحقيقية معروفة",
        "deterministic": "حتمي بالـ seeds الثابتة (التجربة تتكرر بنفس النتيجة)",
        "episodic": "episodic: كل تجربة بتبدأ من نظام جديد",
        "static": "static: التسجيل ثابت أثناء القياس",
        "discrete": "متقطع: دورات وأحداث وحالات محددة",
        "agents": "multi-agent: بيشغّل نسخة كاملة من النظام لكل تجربة",
    }

    def __init__(self, bus, db, out_dir: str | Path | None = None):
        super().__init__(bus, db)
        self.out_dir = Path(out_dir) if out_dir else CONFIG.db_path.parent / "experiments"

    # ---------- 1) مقارنة اختيار المصادر ----------
    def _trial(self, strategy: str, seed: int, cycles: int) -> dict:
        system = build_system(Database(":memory:"))
        seed_sources(system["db"])
        if strategy != "aco":
            system["bus"].register("source_selector", _baseline_handler(system["db"], strategy))
        for c in range(cycles):
            system["coordinator"].run_cycle(seed=seed * 10 + c)
        status, tr = _story_status(system["db"]), truth()
        return {
            "coverage": len(status) / len(tr),
            "correct": sum(1 for sid, st in status.items() if tr[sid] == st) / len(tr),
            "articles": len(system["db"].get_articles()),
        }

    def compare_strategies(self, cycles_list=(2, 3, 4, 5), seeds: int = 5) -> dict:
        """لكل عدد دورات: متوسط الأداء لكل طريقة (ACO و random على عدة seeds، والباقي حتمي)."""
        out = {}
        for cycles in cycles_list:
            row = {}
            for strat in STRATEGIES:
                n = seeds if strat in ("aco", "random") else 1
                trials = [self._trial(strat, s, cycles) for s in range(n)]
                row[strat] = {k: round(statistics.mean(t[k] for t in trials), 3)
                              for k in ("coverage", "correct", "articles")}
            out[str(cycles)] = row
        return out

    # ---------- 2) دقة التحقق ----------
    def verification_accuracy(self) -> dict:
        system = build_system(Database(":memory:"))
        seed_sources(system["db"])
        system["collector"].collect([s.id for s in system["db"].get_sources()])
        system["nlp"].process()
        system["verification"].verify()
        status, tr = _story_status(system["db"]), truth()
        confusion: dict[str, dict[str, int]] = {}
        for sid, expected in tr.items():
            got = status.get(sid, "missing")
            confusion.setdefault(expected, {}).setdefault(got, 0)
            confusion[expected][got] += 1
        correct = sum(1 for sid, st in status.items() if tr[sid] == st)
        return {"accuracy": round(correct / len(tr), 3), "correct": correct, "total": len(tr),
                "confusion": confusion}

    # ---------- التقرير ----------
    def evaluate(self, cycles_list=(2, 3, 4, 5), seeds: int = 5, save: bool = True) -> dict:
        report = {
            "created_at": now_iso(),
            "params": {"cycles_list": list(cycles_list), "seeds": seeds, "aco": {k: str(v) if isinstance(v, Path) else v
                                                                  for k, v in asdict(CONFIG).items()}},
            "strategies": self.compare_strategies(cycles_list, seeds),
            "verification": self.verification_accuracy(),
            "note": "البيانات تجريبية ومصنوعة يدوياً: دقة التحقق هنا لا تُعمَّم على أخبار حقيقية.",
        }
        if save:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            name = "exp-" + report["created_at"].replace(":", "-") + ".json"
            (self.out_dir / name).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report

    def handle(self, msg: Message) -> dict | None:
        if msg.content.get("task") == "evaluate":
            return self.evaluate(msg.content.get("cycles_list", (2, 3, 4, 5)), msg.content.get("seeds", 5))
        return {"error": f"unknown task: {msg.content.get('task')}"}