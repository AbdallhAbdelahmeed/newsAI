from madar.agents.source_selector import (
    ACOSelector, SourceSelectorAgent, baseline_greedy, baseline_random,
    baseline_top_reliability, estimate_values, optimal, total_cost, utility,
)
from madar.bus import MessageBus
from madar.database import Database, seed_sources
from madar.models import Message


def make():
    db = Database(":memory:")
    seed_sources(db)
    return db, MessageBus(db)


def test_seed_is_idempotent():
    db, _ = make()
    assert seed_sources(db) == 0
    assert len(db.get_sources()) == 10


def test_budget_respected_and_deterministic():
    db, bus = make()
    agent = SourceSelectorAgent(bus, db)
    r1, r2 = agent.select(), agent.select()
    assert r1["cost"] <= r1["budget"]
    assert r1 == r2                      # نفس الـ seed = نفس النتيجة


def test_aco_close_to_optimal_and_beats_random():
    db, _ = make()
    sources = db.get_sources()
    by_id = {s.id: s for s in sources}
    est = estimate_values(sources, {})
    res = ACOSelector().run(sources, {})
    _, best_u = optimal(sources, est, 6)
    rand_u = [utility(baseline_random(sources, est, 6, s), by_id, est) for s in range(30)]
    assert res["utility"] >= 0.95 * best_u
    assert res["utility"] > sum(rand_u) / len(rand_u)


def test_agent_answers_over_bus():
    db, bus = make()
    SourceSelectorAgent(bus, db)
    reply = bus.send(Message("achieve", "coordinator", "source_selector",
                             {"task": "select-sources", "budget": 4}))
    assert reply["cost"] <= 4 and reply["selected"]