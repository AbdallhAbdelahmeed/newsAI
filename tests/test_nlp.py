from madar.agents.collector import CollectorAgent
from madar.agents.nlp_agent import NLPAgent, classify, has_negation, normalize, tokenize
from madar.bus import MessageBus
from madar.database import Database, seed_sources
from madar.demo_data import STORIES

ALL = [f"s{i:02d}" for i in range(1, 11)]


def setup(batches):
    db = Database(":memory:")
    seed_sources(db)
    bus = MessageBus(db)
    col, nlp = CollectorAgent(bus, db), NLPAgent(bus, db)
    for b in batches:
        col.collect(b)
        nlp.process()
    return db, nlp


def groups_by_story(db):
    story = {(s, t): st["id"] for st in STORIES for s, t, _ in st["articles"]}
    out = {}
    for a in db.get_articles():
        out.setdefault(a.event_id, set()).add(story[(a.source_id, a.title)])
    return out


def test_each_story_becomes_one_event():
    db, _ = setup([ALL])
    g = groups_by_story(db)
    assert len(g) == len(STORIES)
    assert all(len(v) == 1 for v in g.values())


def test_incremental_batches_give_same_events():
    db, _ = setup([ALL[:5], ALL[5:]])
    g = groups_by_story(db)
    assert len(g) == len(STORIES) and all(len(v) == 1 for v in g.values())


def test_rerun_is_idempotent():
    db, nlp = setup([ALL])
    assert nlp.process()["processed"] == 0
    assert len(db.search_events()) == len(STORIES)


def test_claim_is_not_a_denial():
    db, _ = setup([ALL])
    for e in db.search_events():
        assert not has_negation(e.claim), e.claim


def test_helpers():
    assert normalize("الفَائِدة") == "الفايده"
    assert classify("المنتخب فاز بالمباراة", "general") == "sports"
    assert classify("كلام عام", "politics") == "politics"
    assert "ال" not in tokenize("البنك")[0][:2]
    assert has_negation("نفت الحكومة") and has_negation("لا صحة لما نشر")
    assert not has_negation("أعلنت الحكومة")