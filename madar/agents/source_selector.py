"""Agent 2: Source Selector — يختار مجموعة المصادر باستخدام ACO (Ant Colony Optimization).

المشكلة: عندنا مصادر كتير، وميزانية محدودة (مجموع تكلفة المصادر).
الحل (Solution) = مجموعة مصادر ما يتعداش مجموع تكلفتها الميزانية.
النمل بيبني حلول، والـ pheromone بيتراكم على المصادر اللي بتطلع في حلول كويسة.
"""
from __future__ import annotations

import itertools
import random

from ..config import CONFIG, Config
from ..database import Database
from ..models import Message, Source
from .base import BaseAgent

AGENCY_REPEAT_FACTOR = 0.4   # مصدر تاني من نفس الوكالة قيمته 40% بس (مش مستقل)
CATEGORY_BONUS = 0.15        # مكافأة لتغطية قسم جديد
PRIOR_STRENGTH = 3           # وزن التقدير المبدئي مقابل التاريخ
TAU_MIN, TAU_MAX = 0.1, 5.0  # حدود الـ pheromone (MAX-MIN) لمنع الركود المبكر


# ------------------------------------------------------------------
# دوال التقييم (بتستخدمها ACO والـ baselines والـ Evaluation Agent بنفس الشكل)
# ------------------------------------------------------------------
def estimate_values(sources: list[Source], history: dict[str, tuple[int, int]]) -> dict[str, float]:
    """تقدير قيمة كل مصدر من التاريخ فقط: (useful + prior) / (fetched + strength).
    من غير تاريخ بيرجع لتقدير reliability المبدئي."""
    est = {}
    for s in sources:
        fetched, useful = history.get(s.id, (0, 0))
        est[s.id] = (useful + PRIOR_STRENGTH * s.reliability) / (fetched + PRIOR_STRENGTH)
    return est


def utility(selected: list[str], by_id: dict[str, Source], est: dict[str, float]) -> float:
    """جودة الحل: مجموع قيم المصادر، مع خصم المصادر المكررة من نفس الوكالة،
    ومكافأة تغطية أقسام مختلفة."""
    seen_agencies: set[str] = set()
    seen_cats: set[str] = set()
    total = 0.0
    for sid in sorted(selected, key=lambda i: (-est[i], i)):
        s = by_id[sid]
        factor = 1.0 if s.agency not in seen_agencies else AGENCY_REPEAT_FACTOR
        total += est[sid] * factor
        seen_agencies.add(s.agency)
        if s.category not in seen_cats:
            total += CATEGORY_BONUS
            seen_cats.add(s.category)
    return total


def total_cost(selected: list[str], by_id: dict[str, Source]) -> int:
    return sum(by_id[i].cost for i in selected)


# ------------------------------------------------------------------
# ACO
# ------------------------------------------------------------------
class ACOSelector:
    def __init__(self, cfg: Config = CONFIG):
        self.cfg = cfg

    def run(self, sources: list[Source], history: dict[str, tuple[int, int]],
            budget: int | None = None, seed: int | None = None) -> dict:
        cfg = self.cfg
        budget = cfg.budget if budget is None else budget
        rng = random.Random(cfg.seed if seed is None else seed)
        by_id = {s.id: s for s in sources}
        est = estimate_values(sources, history)
        tau = {s.id: 1.0 for s in sources}

        best_sel: list[str] = []
        best_u = 0.0
        trace: list[float] = []

        for _ in range(cfg.num_iterations):
            solutions = []
            for _ant in range(cfg.num_ants):
                sel = self._build_solution(sources, by_id, est, tau, budget, rng)
                solutions.append((utility(sel, by_id, est), sel))
            for u, sel in solutions:
                if u > best_u:
                    best_u, best_sel = u, sel

            # تبخر
            for sid in tau:
                tau[sid] *= (1 - cfg.evaporation)
            # ترسيب: كل نملة بنسبة جودة حلها
            for u, sel in solutions:
                for sid in sel:
                    tau[sid] += cfg.q * (u / best_u)
            # تعزيز أحسن حل (elitist)
            for sid in best_sel:
                tau[sid] += cfg.q
            for sid in tau:
                tau[sid] = min(TAU_MAX, max(TAU_MIN, tau[sid]))
            trace.append(round(best_u, 4))

        return {
            "selected": sorted(best_sel),
            "utility": round(best_u, 4),
            "cost": total_cost(best_sel, by_id),
            "budget": budget,
            "trace": trace,
            "pheromone": {k: round(v, 3) for k, v in tau.items()},
            "params": {"ants": cfg.num_ants, "iterations": cfg.num_iterations, "alpha": cfg.alpha,
                       "beta": cfg.beta, "evaporation": cfg.evaporation, "seed": cfg.seed if seed is None else seed},
        }

    def _build_solution(self, sources, by_id, est, tau, budget, rng) -> list[str]:
        cfg = self.cfg
        sel: list[str] = []
        remaining = budget
        candidates = [s for s in sources if s.cost <= remaining]
        while candidates:
            base_u = utility(sel, by_id, est)
            weights = []
            for s in candidates:
                gain = max(utility(sel + [s.id], by_id, est) - base_u, 1e-6)
                eta = gain / s.cost                      # الـ heuristic: مكسب لكل وحدة تكلفة
                weights.append((tau[s.id] ** cfg.alpha) * (eta ** cfg.beta))
            chosen = rng.choices(candidates, weights=weights, k=1)[0]
            sel.append(chosen.id)
            remaining -= chosen.cost
            candidates = [c for c in candidates if c.id != chosen.id and c.cost <= remaining]
        return sel


# ------------------------------------------------------------------
# Baselines للمقارنة (هيستخدمها Evaluation Agent)
# ------------------------------------------------------------------
def _fill(order: list[Source], budget: int) -> list[str]:
    sel, remaining = [], budget
    for s in order:
        if s.cost <= remaining:
            sel.append(s.id)
            remaining -= s.cost
    return sorted(sel)


def baseline_random(sources, est, budget, seed=0) -> list[str]:
    order = list(sources)
    random.Random(seed).shuffle(order)
    return _fill(order, budget)


def baseline_greedy(sources, est, budget) -> list[str]:
    """أعلى قيمة لكل وحدة تكلفة."""
    return _fill(sorted(sources, key=lambda s: (-est[s.id] / s.cost, s.id)), budget)


def baseline_top_reliability(sources, est, budget) -> list[str]:
    """أعلى قيمة بغض النظر عن التكلفة."""
    return _fill(sorted(sources, key=lambda s: (-est[s.id], s.id)), budget)


def optimal(sources, est, budget, by_id=None) -> tuple[list[str], float]:
    """الحل الأمثل بالتجربة الكاملة (brute force) — للمقارنة فقط، مناسب لعدد مصادر صغير."""
    by_id = by_id or {s.id: s for s in sources}
    best, best_u = [], 0.0
    for r in range(1, len(sources) + 1):
        for combo in itertools.combinations(sources, r):
            if sum(s.cost for s in combo) <= budget:
                ids = [s.id for s in combo]
                u = utility(ids, by_id, est)
                if u > best_u:
                    best, best_u = sorted(ids), u
    return best, best_u


# ------------------------------------------------------------------
# الـ Agent
# ------------------------------------------------------------------
class SourceSelectorAgent(BaseAgent):
    name = "source_selector"
    agent_type = "utility-based + learning"
    peas = {
        "performance": "جودة مجموعة المصادر المختارة (قيمة متوقعة عالية، استقلالية، تنوع) داخل الميزانية",
        "environment": "قائمة المصادر + تاريخ الجلب السابق",
        "actuators": "إرسال قائمة المصادر المختارة للـ Coordinator",
        "sensors": "بيانات المصادر (تكلفة، وكالة، قسم) وسجل الجلب fetch_log",
    }
    odesda = {
        "observable": "جزئي: الجودة الحقيقية للمصدر مجهولة قبل الجلب (تقدير من التاريخ)",
        "deterministic": "عشوائي: ACO فيه اختيار احتمالي (seed يثبّته)",
        "episodic": "تتابعي: نتائج كل دورة تغيّر تقدير الدورة اللي بعدها",
        "static": "شبه ثابت: المصادر ثابتة أثناء الاختيار",
        "discrete": "متقطع: مصادر منفصلة وميزانية بأعداد صحيحة",
        "agents": "multi-agent: يتواصل مع Coordinator و Collector",
    }

    def __init__(self, bus, db: Database, cfg: Config = CONFIG):
        super().__init__(bus, db)
        self.aco = ACOSelector(cfg)

    def history(self) -> dict[str, tuple[int, int]]:
        agg: dict[str, list[int]] = {}
        for row in self.db.get_fetch_log():
            a = agg.setdefault(row["source_id"], [0, 0])
            a[0] += row["fetched"]
            a[1] += row["useful"]
        return {k: (v[0], v[1]) for k, v in agg.items()}

    def select(self, budget: int | None = None, seed: int | None = None) -> dict:
        return self.aco.run(self.db.get_sources(), self.history(), budget, seed)

    def handle(self, msg: Message) -> dict | None:
        if msg.content.get("task") == "select-sources":
            return self.select(msg.content.get("budget"), msg.content.get("seed"))
        return {"error": f"unknown task: {msg.content.get('task')}"}