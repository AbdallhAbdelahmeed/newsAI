from madar.agents.coordinator import build_system
from madar.database import Database, seed_sources

db = Database(":memory:")
seed_sources(db)
system = build_system(db)
coord = system["coordinator"]

for i in range(1, 5):
    r = coord.run_cycle()
    print(f"دورة {r['run_id']}: مصادر {r['selected']} (تكلفة {r['cost']}/{r['budget']}) | "
          f"أخبار جديدة: {r['new_articles']} | أحداث: {r['events_touched']} | حالات: {r['statuses']} | مفيدة: {r['useful']}")

print()
print("إجمالي:", len(db.get_articles()), "خبر،", len(db.search_events()), "حدث")
print("رسائل بين الـ agents:", len(db.get_messages(10000)))