"""شكل البيانات في النظام (العقود بين الـ agents)."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Status(str, Enum):
    """حالة التحقق من الحدث."""
    VERIFIED = "Verified"      # مدعوم بمصادر مستقلة
    UNVERIFIED = "Unverified"  # أدلة غير كافية
    DISPUTED = "Disputed"      # أدلة متعارضة


class Stance(str, Enum):
    """موقف الدليل من الادعاء."""
    SUPPORT = "support"
    CONTRADICT = "contradict"
    NEUTRAL = "neutral"


@dataclass
class Source:
    id: str
    name: str
    url: str
    agency: str           # الجهة الأم: نسخ نفس الوكالة لا تُحسب مصدرًا مستقلًا
    category: str = "general"
    cost: int = 1         # تكلفة الجلب من هذا المصدر (تُحسب من الميزانية)
    reliability: float = 0.5   # تقدير تحريري مستقل عن نجاح الجلب


@dataclass
class Article:
    id: str
    source_id: str
    agency: str
    title: str
    text: str
    url: str
    published_at: str = field(default_factory=now_iso)
    category: str = ""
    keywords: list[str] = field(default_factory=list)
    event_id: str | None = None
    collected_run: int | None = None
    origin: str = ""
    ignored: bool = False


@dataclass
class Evidence:
    article_id: str
    source_id: str
    agency: str
    stance: Stance
    snippet: str
    url: str


@dataclass
class Event:
    id: str
    title: str
    claim: str = ""
    category: str = ""
    status: Status = Status.UNVERIFIED
    support_score: float = 0.0
    independent_sources: int = 0
    updated_at: str = field(default_factory=now_iso)
    article_ids: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = self.status.value
        for e, ev in zip(d["evidence"], self.evidence):
            e["stance"] = ev.stance.value
        return d


@dataclass
class Message:
    """رسالة بين الـ agents على نمط KQML (من Section 3)."""
    performative: str   # ask-one, ask-all, tell, achieve, reply ...
    sender: str
    receiver: str
    content: dict
    ontology: str = "news"
    language: str = "python-dict"
    timestamp: str = field(default_factory=now_iso)
