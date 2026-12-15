import sqlite3

import pytest
from fastapi.testclient import TestClient

from madar.agents.collector import canonical_url, parse_feed, FeedError
from madar.agents.coordinator import build_system
from madar.agents.source_selector import FeedHistory, estimate_values
from madar.api.main import create_app
from madar.database import Database, seed_sources
from madar.models import Source


class Responses:
    def __init__(self, *items):
        self.items = iter(items)
        self.calls = 0

    def fetch(self, source):
        self.calls += 1
        response = next(self.items)
        if isinstance(response, Exception):
            raise response
        return response


def feed_system(*responses):
    db = Database(":memory:")
    db.save_source(Source("one", "قناة", "demo://one", "ناشر", reliability=.95))
    system = build_system(db)
    system["collector"].demo = Responses(*responses)
    return system


def item(title="الحكومة تقرر زيادة أسعار الوقود"):
    return {"title": title, "text": title, "url": "https://example.org/1"}


@pytest.mark.parametrize("response,expected", [(TimeoutError("down"), "failed"), ([], "empty"),
                                                (FeedError("invalid", "HTML"), "invalid")])
def test_cooldown_skips_two_complete_cycles_then_probes(response, expected):
    system = feed_system(response, response, [item()])
    run = system["coordinator"].run_cycle
    db = system["db"]
    first, second = run(), run()
    assert first["per_source"]["one"]["status"] == expected
    assert second["cost"] == 1
    h = system["selector"].history()["one"]
    assert h.score < FeedHistory().score and h.retry_at == 5
    assert h.failures == (0 if expected == "empty" else 2)
    for rid in (3, 4):
        r = run()
        assert r["run_id"] == rid and r["cost"] == 0 and not r["selected"]
        assert db.latest_run()["state"] == "no_sources"
    recovery = run()
    assert recovery["rounds"][0]["probe"] == "one"
    assert recovery["cost"] <= recovery["budget"] and recovery["new_articles"] == 1
    assert system["collector"].demo.calls == 3
    assert system["selector"].history()["one"].retry_at == 0
    assert db.get_sources()[0].reliability == .95


def test_health_does_not_use_editorial_rating_and_old_rows_remain_readable(tmp_path):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE fetch_log(run_id INTEGER, source_id TEXT, fetched INTEGER, useful INTEGER);
            CREATE TABLE articles(id TEXT PRIMARY KEY, source_id TEXT, agency TEXT, title TEXT, text TEXT,
                url TEXT, published_at TEXT, category TEXT, keywords TEXT, event_id TEXT);
            INSERT INTO fetch_log VALUES(7,'s01',30,10);
            INSERT INTO fetch_log VALUES(8,'s02',0,0);
            INSERT INTO articles VALUES('a','s01','n','title','text','url','2020','general','[]',NULL);
        """)
    conn.close()
    db = Database(path)
    seed_sources(db)
    assert db.get_articles()[0].title == "title"
    history = build_system(db)["selector"].history()
    values = estimate_values(db.get_sources(), history)
    assert values["s01"] == pytest.approx(2/3 * 11.5/33)
    assert values["s02"] < .25 and history["s02"].failures == 0
    db.update_reliability("s01", 0.1)
    seed_sources(db)
    assert values == estimate_values(db.get_sources(), history)
    assert db.next_run_id() == 9
    db.close()
    db = Database(path)
    assert len(db.get_fetch_log()) == 2
    db.close()


def test_bad_feed_is_not_a_valid_empty_feed_and_full_body_wins():
    assert parse_feed(b"<rss><channel/></rss>") == []
    for xml, reason in [(b"<html/>", "invalid"), (b"<rss><item/></rss>", "rejected")]:
        with pytest.raises(FeedError) as exc:
            parse_feed(xml)
        assert exc.value.status == reason
    entry = parse_feed(b"""<feed><entry><title>A</title><summary>B</summary>
      <content>Complete text</content><link href="https://example.org/1"/>
      <link rel="self" href="ignored"/><published>2020-01-01T02:00:00+02:00</published>
      <source>Wire</source></entry></feed>""")[0]
    assert entry["text"] == "Complete text" and entry["origin"] == "Wire"
    assert entry["published_at"] == "2020-01-01T00:00:00+00:00"
    assert canonical_url("https://example.org/x?utm_source=a&id=7#top") == "https://example.org/x?id=7"


def test_same_link_correction_reprocessed_once_and_empty_cycle_no_reverify():
    corrected = item("المنتخب يفوز ببطولة كرة القدم")
    system = feed_system([item()], [corrected], [corrected])
    db = system["db"]
    run = system["coordinator"].run_cycle
    run()
    r = run()
    assert r["new_articles"] == 0 and r["updated_articles"] == 1
    assert len(db.search_events()) == len(db.get_articles()) == 1
    assert db.search_events()[0].title == corrected["title"]
    assert db.conn.execute("SELECT title FROM article_versions").fetchone()[0] == item()["title"]
    db.conn.execute("UPDATE events SET updated_at='original'")
    assert run()["events_touched"] == 0
    assert db.search_events()[0].updated_at == "original"


def test_scale_guard_and_lab_controls_are_independent_from_live_collection():
    db = Database(":memory:")
    for i in range(40):
        db.save_source(Source(f"f{i}", str(i), f"demo://f{i}", str(i)))
    with TestClient(create_app(db)) as client:
        assert len(client.get("/api/sources").json()) == 50
        for beta in (0, 1, 2, 3):
            r = client.get("/api/aco", params={"budget": 6, "seed": 0, "alpha": 0, "beta": beta}).json()
            assert r["optimal_utility"] is None and r["optimal_skipped"]
            assert r["params"]["alpha"] == 0 and r["params"]["beta"] == beta and r["params"]["seed"] == 0
            assert len(r["baselines"]) == 3 and r["cost"] <= 6
        assert client.get("/api/aco?budget=0").status_code == 422
        assert client.post("/api/cycle?budget=-1").status_code == 422
        assert client.get("/api/stats").json()["cycles"] == 0


def test_bad_link_does_not_abort_valid_items_in_the_same_feed():
    broken = {**item(), "url": "https://[bad"}
    system = feed_system([broken, item()], [broken])
    run = system["coordinator"].run_cycle
    first, second = run(), run()
    assert first["new_articles"] == 1 and first["per_source"]["one"]["rejected"] == 1
    assert second["per_source"]["one"]["status"] == "rejected"
    assert second["per_source"]["one"]["fetched"] == 0
