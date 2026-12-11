from madar.agents.evaluation import EvaluationAgent
from madar.bus import MessageBus
from madar.database import Database

db = Database(":memory:")
rep = EvaluationAgent(MessageBus(db), db).evaluate(save=True)

print("مقارنة طرق اختيار المصادر (نفس الميزانية، 5 seeds لـ ACO و random)")
print("coverage = نسبة القصص اللي اتلقت | correct = نسبة القصص اللي حالتها طلعت صح")
print()
print(f"{'الدورات':8}{'الطريقة':18}{'coverage':>10}{'correct':>10}")
for cycles, row in rep["strategies"].items():
    for strat, m in row.items():
        print(f"{cycles:8}{strat:18}{m['coverage']:>10}{m['correct']:>10}")
    print()
v = rep["verification"]
print(f"دقة التحقق: {v['correct']}/{v['total']} = {v['accuracy']}")
print("confusion:", v["confusion"])
print()
print(rep["note"])