from madar.agents.coordinator import build_system
from madar.database import Database, seed_sources
from madar.demo_data import STORIES
from madar.models import Message

TOTAL = sum(len(st["articles"]) for st in STORIES)


def system():
    db = Database(":memory:")
    seed_sources(db)
    return build_system(db)


def test_full_cycle():
    s = system()
    r = s["coordinator"].run_cycle()
    assert r["cost"] <= r["budget"]
    assert r["new_articles"] > 0 and r["events_touched"] > 0
    assert sum(r["statuses"].values()) == r["events_touched"]
    assert all(e.status.value in ("Verified", "Unverified", "Disputed") for e in s["db"].search_events())


def test_history_is_updated_and_bounded():
    s = system()
    r = s["coordinator"].run_cycle()
    log = [x for x in s["db"].get_fetch_log() if x["run_id"] == r["run_id"]]
    assert {x["source_id"] for x in log} == set(r["selected"])
    assert all(0 <= x["useful"] <= x["fetched"] for x in log)


def test_repeated_cycles_never_duplicate_and_cover_everything():
    s = system()
    for _ in range(6):
        s["coordinator"].run_cycle()
    assert len(s["db"].get_articles()) <= TOTAL                    # مفيش تكرار
    assert len(s["db"].search_events()) <= len(STORIES)
    assert len({a.source_id for a in s["db"].get_articles()}) > 5  # النظام جرّب مصادر أكتر


def test_cycle_over_bus_is_logged_as_messages():
    s = system()
    reply = s["bus"].send(Message("achieve", "ui", "coordinator", {"task": "run-cycle"}))
    assert reply["run_id"] == 1
    kinds = {m["performative"] for m in s["db"].get_messages(200)}
    assert {"ask-one", "achieve", "reply"} <= kinds