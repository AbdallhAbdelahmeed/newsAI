"""إعدادات المشروع كلها في مكان واحد.
عدّل القيم هنا بدل ما تدوّر عليها في الكود."""
from dataclasses import dataclass
from pathlib import Path
from os import getenv

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    # ---- المسارات ----
    db_path: Path = BASE_DIR / "data" / "madar.db"
    sources_file: Path = BASE_DIR / "data" / "sources.json"
    live_db_path: Path = BASE_DIR / "data" / "madar_live.db"          # قاعدة بيانات منفصلة لوضع Live
    live_sources_file: Path = BASE_DIR / "data" / "sources.live.json"   # مصادر RSS الحقيقية

    # ---- الجلب الحي ----
    fetch_timeout: int = 15      # ثواني الانتظار لكل مصدر (بتتجرب مرتين لو انتهت المهلة)
    failure_limit: int = 2
    cooldown_cycles: int = 2
    automatic_interval_minutes: int = 15
    followup_budget: int = 2
    message_history_limit: int = 200
    embedding_model: str = getenv("MADAR_EMBEDDING_MODEL", "")  # optional local directory
    embedding_threshold: float = 0.83
    cluster_hours: int = 72
    similarity_threshold: float = 0.25
    min_contra_weight: float = 0.5
    max_exact_subsets: int = 65_536
    # ---- ACO (اختيار المصادر) ----
    num_ants: int = 10          # عدد النمل في كل تكرار
    num_iterations: int = 20    # عدد التكرارات
    alpha: float = 1.0          # أهمية الـ pheromone
    beta: float = 2.0           # أهمية الـ heuristic (جودة المصدر)
    evaporation: float = 0.5    # معدل التبخر
    q: float = 1.0              # كمية الـ pheromone المُضافة
    budget: int = 6             # الميزانية: مجموع تكلفة المصادر المسموح بجلبها
    seed: int = 42              # لتكرار نفس التجربة بنفس النتيجة

    # ---- التحقق ----
    min_independent_sources: int = 2   # أقل عدد مصادر مستقلة لحالة Verified
    max_reverify_rounds: int = 2       # أقصى عدد مرات إعادة التحقق


CONFIG = Config()
