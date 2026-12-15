"""Agent 2: Source Selector — يختار مجموعة المصادر باستخدام ACO (Ant Colony Optimization).

المشكلة: عندنا مصادر كتير، وميزانية محدودة (مجموع تكلفة المصادر).
الحل (Solution) = مجموعة مصادر ما يتعداش مجموع تكلفتها الميزانية.
النمل بيبني حلول، والـ pheromone بيتراكم على المصادر اللي بتطلع في حلول كويسة.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, replace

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
@dataclass
class FeedHistory:
    attempts: int = 0
    readable: int = 0
    fetched: int = 0
    useful: int = 0
    failures: int = 0
    empty: int = 0
    last_run: int = 0
    last_status: str = "untested"
    last_error: str | None = None
    elapsed_ms: int | None = None

    @property
    def availability(self):
        # Probability of receiving readable items, including valid but empty feeds.
        return (self.readable + 1) / (self.attempts + 2)

    @property
    def usefulness(self):
        return (self.useful + PRIOR_STRENGTH / 2) / (self.fetched + PRIOR_STRENGTH)

    @property
    def score(self):
        return self.availability * self.usefulness

    @property
    def retry_at(self):
        if max(self.failures, self.empty) >= CONFIG.failure_limit:
            return self.last_run + CONFIG.cooldown_cycles + 1
        return 0


def feed_history(db: Database) -> dict[str, FeedHistory]:
    stats = {}
    for row in db.feed_summary():
        fields = dict(row)
        sid = fields.pop("source_id")
        stats[sid] = FeedHistory(**fields)
    return stats


def estimate_values(sources: list[Source], history: dict[str, FeedHistory]) -> dict[str, float]:
    """Editorial reliability is reserved for evidence. Unseen feeds start at 0.25."""
    return {s.id: history.get(s.id, FeedHistory()).score for s in sources}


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

    def run(self, sources: list[Source], history: dict[str, FeedHistory],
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
        agency_best, categories = {}, set()
        while candidates:
            weights = []
            for s in candidates:
                # Exact marginal gain of utility(), without sorting each candidate set.
                value = est[s.id]
                previous = agency_best.get(s.agency, 0)
                gain = value - (1 - AGENCY_REPEAT_FACTOR) * min(previous, value)
                if s.category not in categories:
                    gain += CATEGORY_BONUS
                eta = max(gain, 1e-6) / s.cost
                weights.append((tau[s.id] ** cfg.alpha) * (eta ** cfg.beta))
            chosen = rng.choices(candidates, weights=weights, k=1)[0]
            sel.append(chosen.id)
            categories.add(chosen.category)
            agency_best[chosen.agency] = max(agency_best.get(chosen.agency, 0), est[chosen.id])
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
    """اختيار مرجعي بالموثوقية التحريرية فقط."""
    return _fill(sorted(sources, key=lambda s: (-s.reliability, s.id)), budget)


def optimal(sources, est, budget, by_id=None) -> tuple[list[str], float | None]:
    """Bound exact comparison, even when called outside the API."""
    candidates = [s for s in sources if s.cost <= budget]
    if len(candidates) >= CONFIG.max_exact_subsets.bit_length():
        return [], None
    by_id = by_id or {s.id: s for s in sources}
    best, best_u = [], 0.0

    def search(start, remaining, ids):
        nonlocal best, best_u
        for i in range(start, len(candidates)):
            s = candidates[i]
            if s.cost > remaining:
                continue
            selection = ids + [s.id]
            u = utility(selection, by_id, est)
            if u > best_u:
                best, best_u = sorted(selection), u
            search(i + 1, remaining - s.cost, selection)

    search(0, budget, [])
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
        "sensors": "الإتاحة والعائد وسجل الأعطال ومحاولات التعافي وطلبات استكمال الأدلة",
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

    def history(self) -> dict[str, FeedHistory]:
        return feed_history(self.db)

    def eligible(self, run_id, history):
        return [s for s in self.db.get_sources()
                if history.get(s.id, FeedHistory()).retry_at <= run_id]

    def select(self, budget=None, seed=None, *, run_id=None, exclude=(), requests=None,
               strategy="aco", alpha=None, beta=None, probe=True, history=None) -> dict:
        cfg = self.aco.cfg
        budget = cfg.budget if budget is None else budget
        if history is None:
            history = self.history()
        sources = [s for s in self.eligible(run_id or self.db.next_run_id(), history)
                   if s.id not in exclude]
        if requests is not None:
            # A follow-up must be from a new origin and cover a relevant section.
            sources = [s for s in sources if any(
                s.agency not in req["agencies"] and s.category in ("general", req["category"])
                for req in requests)]
        by_id = {s.id: s for s in sources}
        est = estimate_values(sources, history)
        # Force at most one affordable recovery trial per cycle, oldest first.
        due = [s for s in sources if s.cost <= budget and s.id in history and history[s.id].retry_at]
        trial = None
        if due and probe and requests is None:
            trial = min(due, key=lambda s: (history[s.id].last_run, s.id))
        # Avoid starving expensive, untested feeds when cheap feeds fill every budget.
        explore = None
        if probe and history and not trial:
            untested = [s for s in sources if s.cost <= budget and s.id not in history]
            if untested:
                explore = min(untested, key=lambda s: (-s.cost, s.id))
        if probe:
            sources = [s for s in sources if s not in due and s != explore]
        fixed = trial or explore
        remaining = budget - (fixed.cost if fixed else 0)
        if strategy == "aco":
            if alpha is not None or beta is not None:
                cfg = replace(cfg, alpha=cfg.alpha if alpha is None else alpha,
                              beta=cfg.beta if beta is None else beta)
            engine = self.aco if cfg is self.aco.cfg else ACOSelector(cfg)
            result = engine.run(sources, history, remaining, seed)
        else:
            if strategy == "random":
                selected = baseline_random(sources, est, remaining, seed)
            elif strategy == "greedy":
                selected = baseline_greedy(sources, est, remaining)
            elif strategy == "top_reliability":
                selected = baseline_top_reliability(sources, est, remaining)
            else:
                raise ValueError("unknown strategy")
            result = {"selected": selected}
        selected = sorted(result["selected"] + ([fixed.id] if fixed else []))
        result.update(selected=selected, budget=budget, cost=total_cost(selected, by_id),
                      utility=round(utility(selected, by_id, est), 4), probe=trial.id if trial else None,
                      exploration=explore.id if explore else None)
        return result

    def handle(self, msg: Message) -> dict | None:
        if msg.content.get("task") == "select-sources":
            c = msg.content
            return self.select(c.get("budget"), c.get("seed"), run_id=c.get("run_id"),
                               exclude=c.get("exclude", ()), requests=c.get("requests"),
                               strategy=c.get("strategy", "aco"))
        return {"error": f"unknown task: {msg.content.get('task')}"}
