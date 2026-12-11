import statistics

from madar.agents.source_selector import (
    SourceSelectorAgent, baseline_greedy, baseline_random,
    baseline_top_reliability, estimate_values, optimal, utility,
)
from madar.bus import MessageBus
from madar.database import Database, seed_sources

db = Database(":memory:")
seed_sources(db)
agent = SourceSelectorAgent(MessageBus(db), db)

res = agent.select()
sources = db.get_sources()
by_id = {s.id: s for s in sources}
est = estimate_values(sources, {})
budget = res["budget"]

print("ACO     :", res["selected"], "utility =", res["utility"], "cost =", res["cost"])
print("التحسن عبر التكرارات:", res["trace"][:8], "...")
best, best_u = optimal(sources, est, budget)
print("الأمثل  :", best, "utility =", round(best_u, 4))
for name, f in [("greedy", baseline_greedy), ("top-reliability", baseline_top_reliability)]:
    sel = f(sources, est, budget)
    print(f"{name:16}:", sel, "utility =", round(utility(sel, by_id, est), 4))
rand = statistics.mean(utility(baseline_random(sources, est, budget, i), by_id, est) for i in range(50))
print("random (متوسط 50):", round(rand, 4))