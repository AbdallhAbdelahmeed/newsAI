"""Agent 5: Verification — يتحقق من كل حدث بمقارنة الأدلة.

الخطوات:
  1) موقف كل خبر من الادعاء: تأييد (support) أو تناقض (contradict)
  2) الاستقلالية: كل وكالة (agency) تتحسب مرة واحدة مهما نسخت مصادرها
  3) الحالة:
       Disputed   = فيه مؤيدين ومعارضين (معارضة بوزن كافي)
       Verified   = مؤيدين من وكالتين مستقلتين على الأقل
       Unverified = غير كده (أدلة غير كافية، مش معناها إن الخبر كاذب)
"""
from __future__ import annotations

from ..config import CONFIG
from ..database import Database
from ..models import Event, Evidence, Message, Stance, Status, now_iso
from .base import BaseAgent
from .nlp_agent import has_negation

MIN_CONTRA_WEIGHT = 0.5   # أقل وزن للمعارضة عشان الحدث يبقى Disputed
SNIPPET_LEN = 140


class VerificationAgent(BaseAgent):
    name = "verification"
    agent_type = "utility-based"
    peas = {
        "performance": "تصنيف صحيح لحالة كل حدث (Verified / Unverified / Disputed) واحتساب المصادر المستقلة فقط",
        "environment": "الأحداث وأخبارها ومصادرها (وكالة، موثوقية)",
        "actuators": "حفظ الأدلة والحالة ودرجة الدعم وعدد المصادر المستقلة",
        "sensors": "نصوص الأخبار، وكالة كل خبر، موثوقية المصدر",
    }
    odesda = {
        "observable": "جزئي: ما نشوفش الحقيقة، بس اللي المصادر نشرته",
        "deterministic": "حتمي: نفس الأدلة تدّي نفس الحالة",
        "episodic": "تتابعي: الحالة بتتغير لما أدلة جديدة توصل",
        "static": "ديناميكي: مصادر ممكن تنشر تأييد أو نفي بعد كده",
        "discrete": "متقطع: ثلاث حالات محددة",
        "agents": "multi-agent: بياخد من NLP ويسلّم للـ Coordinator",
    }

    def verify_event(self, ev: Event, by_id: dict, rel: dict[str, float]) -> Event:
        arts = [by_id[i] for i in ev.article_ids if i in by_id]
        evidence: list[Evidence] = []
        per_agency: dict[str, dict] = {}
        for a in sorted(arts, key=lambda a: (-rel.get(a.source_id, 0), a.id)):
            stance = Stance.CONTRADICT if has_negation(a.title + " " + a.text) else Stance.SUPPORT
            evidence.append(Evidence(a.id, a.source_id, a.agency, stance, a.text[:SNIPPET_LEN], a.url))
            d = per_agency.setdefault(a.agency, {"support": 0, "contradict": 0, "weight": 0.0})
            d[stance.value] += 1
            d["weight"] = max(d["weight"], rel.get(a.source_id, 0))

        # كل وكالة لها صوت واحد
        sup = [d["weight"] for d in per_agency.values() if d["support"] >= d["contradict"]]
        con = [d["weight"] for d in per_agency.values() if d["contradict"] > d["support"]]
        sup_w, con_w = sum(sup), sum(con)

        if sup and con_w >= MIN_CONTRA_WEIGHT:
            status = Status.DISPUTED
        elif len(sup) >= CONFIG.min_independent_sources:
            status = Status.VERIFIED
        else:
            status = Status.UNVERIFIED

        total = sup_w + con_w
        base = sup_w / total if total else 0.0
        factor = min(1.0, len(sup) / CONFIG.min_independent_sources)
        ev.evidence = evidence
        ev.status = status
        ev.support_score = round(base * factor, 2)
        ev.independent_sources = len(per_agency)
        ev.updated_at = now_iso()
        return ev

    def verify(self, event_ids: list[str] | None = None) -> dict:
        by_id = {a.id: a for a in self.db.get_articles()}
        rel = {s.id: s.reliability for s in self.db.get_sources()}
        events = [self.db.get_event(i) for i in event_ids] if event_ids else self.db.search_events()
        statuses = {}
        for ev in events:
            if ev is None:
                continue
            self.db.save_event(self.verify_event(ev, by_id, rel))
            statuses[ev.id] = ev.status.value
        return {"verified": len(statuses), "statuses": statuses}

    def handle(self, msg: Message) -> dict | None:
        if msg.content.get("task") == "verify":
            return self.verify(msg.content.get("events"))
        return {"error": f"unknown task: {msg.content.get('task')}"}