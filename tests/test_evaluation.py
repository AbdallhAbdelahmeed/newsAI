import json

from madar.agents.coordinator import build_system
from madar.agents.evaluation import STRATEGIES, EvaluationAgent
from madar.database import Database, seed_sources


def make(tmp_path):
    db = Database(":memory:")
    seed_sources(db)
    system = build_system(db)
    return db, EvaluationAgent(system["bus"], db, out_dir=tmp_path)


def test_compare_is_complete_bounded_and_repeatable(tmp_path):
    _, ev = make(tmp_path)
    a = ev.compare_strategies((2, 3), seeds=2)
    b = ev.compare_strategies((2, 3), seeds=2)
    assert a == b                                           # نفس الـ seeds = نفس النتيجة
    for row in a.values():
        assert set(row) == set(STRATEGIES)
        for m in row.values():
            assert 0 <= m["coverage"] <= 1 and 0 <= m["correct"] <= 1


def test_verification_accuracy_on_demo_data(tmp_path):
    _, ev = make(tmp_path)
    r = ev.verification_accuracy()
    assert r["total"] == 9 and r["accuracy"] == 1.0


def test_report_saved_with_parameters(tmp_path):
    _, ev = make(tmp_path)
    rep = ev.evaluate((2,), seeds=1)
    files = list(tmp_path.glob("exp-*.json"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["params"]["aco"]["num_ants"] == rep["params"]["aco"]["num_ants"]
    assert saved["params"]["seeds"] == 1


def test_evaluation_does_not_touch_main_database(tmp_path):
    db, ev = make(tmp_path)
    ev.evaluate((2,), seeds=1, save=False)
    assert db.get_articles() == [] and db.search_events() == []