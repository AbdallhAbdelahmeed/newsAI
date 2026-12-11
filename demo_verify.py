from madar.agents.collector import CollectorAgent
from madar.agents.nlp_agent import NLPAgent
from madar.agents.verification import VerificationAgent
from madar.bus import MessageBus
from madar.database import Database, seed_sources

db = Database(":memory:")
seed_sources(db)
bus = MessageBus(db)
CollectorAgent(bus, db).collect([f"s{i:02d}" for i in range(1, 11)])
NLPAgent(bus, db).process()
VerificationAgent(bus, db).verify()

for e in sorted(db.search_events(), key=lambda e: e.status.value):
    print(f"{e.status.value:11} | مستقلة: {e.independent_sources} | درجة الدعم: {e.support_score} | {e.claim}")

print()
fuel = next(e for e in db.search_events() if "الوقود" in e.claim)
print("أدلة حدث الوقود:")
for ev in fuel.evidence:
    print(f"  {ev.stance.value:10} | {ev.agency:12} | {ev.snippet[:50]}")