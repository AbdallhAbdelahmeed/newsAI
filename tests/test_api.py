from fastapi.testclient import TestClient

from madar.api.main import create_app
from madar.database import Database


def client():
    return TestClient(create_app(Database(":memory:")))


def test_empty_then_cycle_fills_events():
    c = client()
    assert c.get("/api/stats").json()["events"] == 0
    r = c.post("/api/cycle")
    assert r.status_code == 200 and r.json()["new_articles"] > 0
    assert c.get("/api/stats").json()["events"] > 0


def test_list_filter_and_detail():
    c = client()
    for _ in range(5):
        c.post("/api/cycle")
    events = c.get("/api/events").json()
    assert len(events) == 9
    assert all(e["status"] in ("Verified", "Unverified", "Disputed") for e in events)
    assert len(c.get("/api/events", params={"status": "Disputed"}).json()) == 2
    detail = c.get(f"/api/events/{events[0]['id']}").json()
    assert detail["evidence"] and {"stance", "agency", "snippet", "url"} <= set(detail["evidence"][0])
    assert c.get("/api/events/nope").status_code == 404


def test_aco_agents_messages_and_reset():
    c = client()
    c.post("/api/cycle")
    aco = c.get("/api/aco").json()
    assert aco["cost"] <= aco["budget"] and set(aco["baselines"]) == {"random", "greedy", "top_reliability"}
    assert len(c.get("/api/agents").json()) == 6
    assert len(c.get("/api/messages", params={"limit": 5}).json()) == 5
    assert len(c.get("/api/sources").json()) == 10
    c.post("/api/reset")
    assert c.get("/api/stats").json()["events"] == 0