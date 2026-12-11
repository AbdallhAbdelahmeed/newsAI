from madar.agents.collector import CollectorAgent
from madar.agents.nlp_agent import NLPAgent
from madar.bus import MessageBus
from madar.database import Database, seed_sources

db = Database(":memory:")
seed_sources(db)
bus = MessageBus(db)
CollectorAgent(bus, db).collect([f"s{i:02d}" for i in range(1, 11)])
r = NLPAgent(bus, db).process()
print("معالج:", r["processed"], "| أحداث جديدة:", r["new_events"])
print()
for e in db.search_events():
    print(f"[{e.category}] ({len(e.article_ids)} أخبار) {e.claim}")
a = db.get_articles()[0]
print()
print("كلمات مفتاحية لأول خبر:", a.keywords)