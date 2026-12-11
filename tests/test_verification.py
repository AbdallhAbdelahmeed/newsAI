from madar.agents.collector import CollectorAgent
from madar.agents.nlp_agent import NLPAgent
from madar.agents.verification import VerificationAgent
from madar.bus import MessageBus
from madar.database import Database, seed_sources
from madar.demo_data import STORIES
from madar.models import Stance

ALL = [f"s{i:02d}" for i in range(1, 11)]


def pipeline():
    db = Database(":memory:")
    seed_sources(db)
    bus = MessageBus(db)
    CollectorAgent(bus, db).collect(ALL)
    NLPAgent(bus, db).process()
    VerificationAgent(bus, db).verify()
    return db


def story_of(db, event):
    story = {(s, t): st for st in STORIES for s, t, _ in st["articles"]}
    by_id = {a.id: a for a in db.get_articles()}
    a = by_id[event.article_ids[0]]
    return story[(a.source_id, a.title)]


def test_all_statuses_match_ground_truth():
    db = pipeline()
    events = db.search_events()
    assert len(events) == len(STORIES)
    for e in events:
        assert e.status.value == story_of(db, e)["truth"], e.claim


def test_copies_from_same_agency_are_not_independent():
    db = pipeline()
    rice = next(e for e in db.search_events() if "الأرز" in e.claim)
    assert len(rice.article_ids) == 2           # مصدرين، لكن نفس الوكالة
    assert rice.independent_sources == 1
    assert rice.status.value == "Unverified"


def test_disputed_has_both_stances():
    db = pipeline()
    fuel = next(e for e in db.search_events() if "الوقود" in e.claim)
    stances = {ev.stance for ev in fuel.evidence}
    assert stances == {Stance.SUPPORT, Stance.CONTRADICT}
    assert fuel.status.value == "Disputed"


def test_verify_is_repeatable():
    db = pipeline()
    before = {e.id: (e.status, e.support_score) for e in db.search_events()}
    VerificationAgent(MessageBus(db), db).verify()
    after = {e.id: (e.status, e.support_score) for e in db.search_events()}
    assert before == after