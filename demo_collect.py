from madar.agents.collector import CollectorAgent
from madar.bus import MessageBus
from madar.database import Database, seed_sources

db = Database(":memory:")
seed_sources(db)
agent = CollectorAgent(MessageBus(db), db)

sources = ["s02", "s04", "s07", "s09", "s10"]      # المصادر اللي اختارها ACO في المرة اللي فاتت
r1 = agent.collect(sources)
print("الدورة 1:", {k: v["new"] for k, v in r1["per_source"].items()}, "| إجمالي جديد:", len(r1["new_articles"]))
r2 = agent.collect(sources)
print("الدورة 2:", {k: v["new"] for k, v in r2["per_source"].items()}, "| إجمالي جديد:", len(r2["new_articles"]))
a = db.get_articles()[0]
print("مثال خبر:", a.source_id, "|", a.agency, "|", a.title)