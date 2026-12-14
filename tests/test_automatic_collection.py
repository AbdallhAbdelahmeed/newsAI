from threading import Event
from time import monotonic, sleep

from fastapi.testclient import TestClient

from madar.agents.collector import DemoFetcher
from madar.api.main import create_app
from madar.database import Database


def wait_for(client, predicate):
    end = monotonic() + 5
    while monotonic() < end:
        state = client.get("/api/collection").json()
        if predicate(state):
            return state
        sleep(.02)
    raise AssertionError(state)


def settings(enabled=True, minutes=2, budget=4):
    return {"enabled": enabled, "interval_minutes": minutes, "budget": budget}


def finished(run):
    return lambda s: not s["running"] and s["last_run"] and s["last_run"]["id"] == run


def test_default_off_validation_recurrence_and_shutdown(tmp_path):
    db = Database(tmp_path / "automatic.db")
    app = create_app(db)
    service = app.state.collection
    now = [0]
    service._clock = lambda: now[0]
    with TestClient(app) as client:
        assert not client.get("/api/collection").json()["enabled"]
        for invalid in (settings(minutes=0), settings(minutes=1441), settings(budget=0), settings(minutes=1.5)):
            assert client.put("/api/collection", json=invalid).status_code == 422
        assert client.put("/api/collection", json=settings()).status_code == 200
        state = wait_for(client, finished(1))
        assert state["enabled"] and state["next_run_at"] and not state["pending_save"]
        assert state["last_run"]["trigger"] == "automatic"
        assert state["last_run"]["summary"]["cost"] <= 4
        assert client.post("/api/reset").status_code == 409
        # Wake the scheduler on either side of the deadline without waiting two minutes.
        now[0] = 119
        client.put("/api/collection", json=settings())
        assert client.get("/api/stats").json()["cycles"] == 1
        now[0] = 120
        client.put("/api/collection", json=settings())
        wait_for(client, finished(2))
        assert client.get("/api/stats").json()["cycles"] == 2
    assert not service._thread.is_alive()
    with TestClient(create_app(db)) as client:
        restored = client.get("/api/collection").json()
        assert restored["enabled"] and restored["budget"] == 4 and restored["interval_minutes"] == 2
        assert restored["last_run"]["id"] == 2
        off = client.put("/api/collection", json=settings(False)).json()
        assert not off["enabled"] and off["next_run_at"] is None
        assert client.post("/api/cycle?seed=0").json()["seed"] == 0
        assert client.post("/api/reset").status_code == 200
        assert client.get("/api/collection").json()["last_run"] is None
    db.close()


def test_busy_rejected_reads_available_and_stop_during_fetch(tmp_path, monkeypatch):
    started, release = Event(), Event()
    original = DemoFetcher.fetch

    def slow(self, source):
        started.set()
        release.wait(timeout=6)
        return original(self, source)

    monkeypatch.setattr(DemoFetcher, "fetch", slow)
    db = Database(tmp_path / "running.db")
    with TestClient(create_app(db)) as client:
        try:
            client.put("/api/collection", json=settings())
            assert started.wait(3)
            assert client.get("/api/collection").json()["running"]
            assert client.post("/api/cycle").status_code == 409
            assert client.post("/api/reset").status_code == 409
            assert client.get("/api/events").json() == []
            state = client.put("/api/collection", json=settings(False)).json()
            assert not state["enabled"] and state["running"] and state["pending_save"]
        finally:
            release.set()
        stopped = wait_for(client, finished(1))
        assert not stopped["pending_save"] and not stopped["enabled"]
        assert stopped["next_run_at"] is None
        assert client.get("/api/events").json()
    assert not db.conn.execute("SELECT enabled FROM collection_settings").fetchone()[0]
    db.close()


def test_scheduler_survives_failed_cycle_and_retries(monkeypatch):
    app = create_app(Database(":memory:"))
    service = app.state.collection
    now = [0]
    service._clock = lambda: now[0]
    with TestClient(app) as client:
        with monkeypatch.context() as patch:
            def fail(*args):
                raise RuntimeError("simulated interruption")

            patch.setattr(service.coordinator, "_collect_rounds", fail)
            client.put("/api/collection", json=settings())
            failed = wait_for(client, finished(1))
            assert failed["last_run"]["state"] == "failed" and failed["next_run_at"]
        now[0] = 121
        client.put("/api/collection", json=settings())
        assert wait_for(client, finished(2))["last_run"]["state"] == "complete"
        client.put("/api/collection", json=settings(False))
