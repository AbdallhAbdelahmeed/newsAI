import numpy as np
import pytest

from madar.agents.coordinator import build_system
from madar.agents.nlp_agent import NLPAgent
from madar.agents.verification import stance_for
from madar.config import CONFIG
from madar.database import Database, seed_sources
from madar.models import Article, Event, Source, Stance, Status


CLAIM = "الحكومة تقرر زيادة أسعار الوقود"
DENIAL = "الحكومة تنفي زيادة أسعار الوقود"


def article(key, title, *, agency=None, body=None, **kwargs):
    return Article(key, key, agency or key, title, body or title, "demo://" + key, **kwargs)


def verify(*articles):
    agent = build_system(Database(":memory:"))["verification"]
    event = Event("event", CLAIM, claim=CLAIM, article_ids=[a.id for a in articles])
    return agent.verify_event(event, {a.id: a for a in articles}, {a.id: .8 for a in articles})


def test_neutral_and_conflicting_votes_cannot_manufacture_support():
    a = article("a", CLAIM)
    b = article("b", "الحكومة تناقش أسعار السلع")
    c = article("c", DENIAL, agency="a")
    assert stance_for(CLAIM, b)[0] == Stance.NEUTRAL
    assert stance_for(CLAIM, article("d", "هل تقرر الحكومة زيادة أسعار الوقود؟"))[0] == Stance.NEUTRAL
    assert stance_for(CLAIM, article("f", CLAIM, body="نفت الوزارة إغلاق المدرسة."))[0] == Stance.SUPPORT
    assert stance_for(CLAIM, article("g", "الحكومة تنفي إلغاء زيادة أسعار الوقود"))[0] == Stance.SUPPORT
    tied = verify(a, b, c)
    assert tied.support_score == 0 and tied.independent_sources == 0
    assert tied.status == Status.UNVERIFIED
    assert verify(a, article("d", DENIAL)).status == Status.DISPUTED


def test_syndication_attribution_and_copies_are_one_vote():
    a = article("a", CLAIM, body="نقلا عن وكالة رويترز أعلنت الحكومة زيادة أسعار الوقود")
    b = article("b", CLAIM, origin="Reuters")
    assert verify(a, b).independent_sources == 1
    text = "قررت الحكومة زيادة أسعار الوقود في جميع أنحاء البلاد بداية من يوم الأحد"
    copies = verify(article("a", CLAIM, body=text), article("b", CLAIM, body=text))
    assert copies.independent_sources == 1 and copies.status == Status.UNVERIFIED
    assert verify(a, article("c", CLAIM)).status == Status.VERIFIED


def test_clustering_synonyms_location_time_and_invalid_text():
    system = build_system(Database(":memory:"))
    db = system["db"]
    db.save_article(article("skip", "في من"))
    assert system["nlp"].process()["ignored"] == 1
    assert db.get_articles(only_unprocessed=True) == []
    for key, title, day in [
        ("a", "ارتفاع أسعار البنزين في مصر", "01"),
        ("b", "الحكومة تعلن زيادة تكلفة الوقود في مصر", "02"),
        ("c", "ارتفاع أسعار البنزين في تونس", "02"),
        ("d", "ارتفاع أسعار البنزين في مصر", "10"),
        ("bad", "عن في من", "10"),
    ]:
        db.save_article(article(key, title, published_at=f"2026-01-{day}T00:00:00+00:00"))
    result = system["nlp"].process()
    assert result["ignored"] == 1 and result["processed"] == 4
    ids = {a.id: a.event_id for a in db.get_articles()}
    assert ids["a"] == ids["b"]
    assert len({ids["a"], ids["c"], ids["d"]}) == 3


class SameStory:
    def fetch(self, source):
        return [{"title": CLAIM, "url": source.url + "/story", "text": CLAIM}]


def test_followup_messages_choose_new_agency_within_budget():
    db = Database(":memory:")
    for sid in ("A", "B", "C"):
        db.save_source(Source(sid, sid, "demo://" + sid, sid))
    system = build_system(db)
    system["collector"].demo = SameStory()
    r = system["coordinator"].run_cycle(budget=2)
    assert r["cost"] == 2 and len(set(r["selected"])) == 2
    assert len(r["rounds"]) == 2 <= CONFIG.max_reverify_rounds + 1
    assert r["statuses"] == {"Verified": 1}
    requests = [m.content for m in system["bus"].history if m.receiver == "source_selector" and
                m.content.get("requests")]
    assert requests[0]["requests"][0]["agencies"] == [r["selected"][0]]
    assert requests[0]["exclude"] == [r["selected"][0]]
    assert requests[0]["budget"] == 1
    assert r["useful"] == {s: 1 for s in r["selected"]}


def test_late_coverage_credits_the_first_source_just_once():
    db = Database(":memory:")
    for sid in ("A", "B"):
        db.save_source(Source(sid, sid, "demo://" + sid, sid))
    system = build_system(db)
    system["collector"].demo = SameStory()
    run = system["coordinator"].run_cycle
    assert run(1)["useful"] == {}
    run(1)
    run(1)
    assert [r["useful"] for r in db.get_fetch_log()] == [1, 1, 0]


def test_failed_cycle_rolls_back_and_releases_run_id():
    db = Database(":memory:")
    seed_sources(db)
    system = build_system(db)

    def fail(msg):
        raise RuntimeError("simulated verification failure")

    system["bus"].register("verification", fail)
    with pytest.raises(RuntimeError):
        system["coordinator"].run_cycle()
    assert db.latest_run()["state"] == "failed"
    assert db.get_articles() == db.search_events() == db.get_fetch_log() == db.get_messages() == []
    assert build_system(db)["coordinator"].run_cycle()["run_id"] == 2


def test_optional_sentence_vectors_can_link_paraphrases_but_do_not_bypass_time_guard():
    class FixedVectors:
        def encode(self, texts, **options):
            assert len(texts) == 3 and options["normalize_embeddings"]
            return np.array([[1., 0.], [1., 0.], [1., 0.]])

    db = Database(":memory:")
    system = build_system(db)
    for key, title, date in [("a", "تعليق الدراسة بالمدارس", "01"),
                             ("b", "إغلاق المؤسسات التعليمية", "02"),
                             ("c", "تعليق الدراسة بالمدارس", "12")]:
        db.save_article(article(key, title, published_at=f"2026-01-{date}T00:00:00+00:00"))
    NLPAgent(system["bus"], db, encoder=FixedVectors()).process()
    assert sorted(len(e.article_ids) for e in db.search_events()) == [1, 2]
