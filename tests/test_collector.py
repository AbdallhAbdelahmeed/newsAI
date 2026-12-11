from madar.agents.collector import CollectorAgent, clean_html, parse_feed
from madar.bus import MessageBus
from madar.database import Database, seed_sources
from madar.demo_data import STORIES
from madar.models import Message


def make():
    db = Database(":memory:")
    seed_sources(db)
    bus = MessageBus(db)
    return db, bus, CollectorAgent(bus, db)


ALL = [f"s{i:02d}" for i in range(1, 11)]
TOTAL = sum(len(st["articles"]) for st in STORIES)


def test_collect_all_then_rerun_adds_nothing():
    db, bus, agent = make()
    r1 = agent.collect(ALL)
    assert len(r1["new_articles"]) == TOTAL == len(db.get_articles())
    r2 = agent.collect(ALL)
    assert r2["new_articles"] == []                # إعادة التشغيل ما بتكررش المعالجة
    assert len(db.get_articles()) == TOTAL


def test_fetch_log_and_unknown_source():
    db, bus, agent = make()
    r = agent.collect(["s01", "zzz"])
    assert r["per_source"]["zzz"]["error"] == "unknown source"
    assert [x["source_id"] for x in db.get_fetch_log()] == ["s01"]


def test_failing_source_does_not_stop_cycle():
    db, bus, agent = make()

    class Broken:
        def fetch(self, source):
            raise RuntimeError("down")

    agent.demo = Broken()
    r = agent.collect(["s01", "s02"])
    assert r["per_source"]["s01"]["error"] == "down"
    assert r["per_source"]["s02"]["error"] == "down"


def test_works_over_bus():
    db, bus, agent = make()
    reply = bus.send(Message("achieve", "coordinator", "collector", {"task": "collect", "sources": ["s05"]}))
    assert reply["per_source"]["s05"]["new"] == 4


def test_rss_parsing():
    rss = """<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>خبر أول</title><link>http://x.org/1</link>
      <description>&lt;p&gt;نص &lt;b&gt;الخبر&lt;/b&gt;&lt;/p&gt;</description></item></channel></rss>"""
    items = parse_feed(rss.encode("utf-8"))
    assert items == [{"title": "خبر أول", "text": "نص الخبر", "url": "http://x.org/1"}]
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title>
      <link href="http://x.org/2"/><summary>S</summary></entry></feed>"""
    assert parse_feed(atom.encode())[0]["url"] == "http://x.org/2"
    assert clean_html("<i>a</i>  b") == "a b"


# ---------- feeds حقيقية بتيجي بعيوب شائعة ----------
def test_parse_feed_tolerates_html_entities_outside_cdata():
    from madar.agents.collector import parse_feed
    xml = ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
           "<item><title>خبر&nbsp;مهم</title><link>https://x.test/1</link>"
           "<description>نص&nbsp;الخبر &amp; تفاصيل</description></item></channel></rss>").encode("utf-8")
    items = parse_feed(xml)
    assert len(items) == 1 and items[0]["url"] == "https://x.test/1"
    assert "خبر" in items[0]["title"]


def test_parse_feed_falls_back_to_regex_on_broken_xml():
    from madar.agents.collector import parse_feed
    xml = ("<rss><channel><item><title><![CDATA[عنوان أول]]></title><link>https://x.test/a</link>"
           "<description><![CDATA[<p>وصف</p>]]></description></item>"
           "<item><title>عنوان ثان</title><link>https://x.test/b</link><br></item></channel>").encode("utf-8")  # ناقص إغلاق
    items = parse_feed(xml)
    assert [i["url"] for i in items] == ["https://x.test/a", "https://x.test/b"]
    assert items[0]["text"] == "وصف"


def test_parse_feed_reads_atom_and_windows_arabic_encoding():
    from madar.agents.collector import parse_feed
    atom = ('<?xml version="1.0" encoding="windows-1256"?><feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry><title>خبر</title><link href="https://x.test/c"/><summary>ملخص</summary></entry></feed>').encode("cp1256")
    items = parse_feed(atom)
    assert items == [{"title": "خبر", "text": "ملخص", "url": "https://x.test/c"}]
