"""Agent 5: Verification — يتحقق من كل حدث بمقارنة الأدلة.

الخطوات:
  1) موقف كل خبر من الادعاء: تأييد (support) أو تناقض (contradict) أو حياد (neutral)
  2) الاستقلالية: كل وكالة (agency) تتحسب مرة واحدة مهما نسخت مصادرها
  3) الحالة:
       Disputed   = فيه مؤيدين ومعارضين (معارضة بوزن كافي)
       Verified   = مؤيدين من وكالتين مستقلتين على الأقل
       Unverified = غير كده (أدلة غير كافية، مش معناها إن الخبر كاذب)
"""
from __future__ import annotations

import re
from collections import defaultdict

from ..config import CONFIG
from ..models import Event, Evidence, Message, Stance, Status, now_iso
from .base import BaseAgent
from .nlp_agent import has_negation, normalize, tokenize, tentative

SNIPPET_LEN = 180
ATTRIBUTION = re.compile(r"(?:نقلا عن|بحسب|وفق(?:ا ل)?|عن وكاله|المصدر)\s*[:\-]?\s*(?:وكاله )?"
                         r"(رويترز|فرانس برس|الانباء الفرنسيه|اسوشيتد برس|الشرق الاوسط|الاناضول|رويترس)\b")
ORIGIN_NAMES = {"رويترس": "رويترز", "الانباء الفرنسيه": "فرانس برس", "reuters": "رويترز",
                "afp": "فرانس برس", "ap": "اسوشيتد برس"}


def stance_for(claim, article):
    """Choose a relevant sentence. Questions, speculation and weak overlap abstain."""
    terms = set(tokenize(claim))
    sentences = [article.title] + re.split(r"(?<=[.!؟?؛])\s+|\n+", article.text)
    best, snippet, stance = -1, article.title, Stance.NEUTRAL
    for sentence in sentences:
        norm = normalize(sentence)
        if not norm.strip():
            continue
        tokens = set(tokenize(sentence))
        common = len(terms & tokens)
        if common < min(2, len(terms)) or not terms or common / len(terms) < 0.25:
            continue
        if tentative(sentence):
            continue
        # An unrelated denial in a separate sentence must not reverse the vote.
        negative = has_negation(sentence)
        if negative and re.search(r"(?:نفي|نفت|ينفي|تنفي) (?:شائعه )?(?:الغاء|وقف|عدم) ", norm):
            negative = any(t in terms for t in ("الغاء", "وقف", "عدم"))
        if not negative and {"زياده", "انخفاض"} <= (terms | tokens) and not (
                {"زياده", "انخفاض"} & terms & tokens):
            negative = True
        if not negative and "زياده" in terms and "زياده" not in tokens:
            continue
        rank = common + (0.5 if negative else 0)
        if rank > best:
            best, snippet = rank, sentence.strip()
            stance = Stance.CONTRADICT if negative else Stance.SUPPORT
    return stance, snippet[:SNIPPET_LEN]


def origin_for(a):
    if a.origin:
        key = normalize(a.origin).strip().removeprefix("وكاله ")
    elif match := ATTRIBUTION.search(normalize(a.text[:250])):
        key = match[1]
    else:
        key = normalize(a.agency).strip().removeprefix("وكاله ")
    return ORIGIN_NAMES.get(key, key)


def independent_origins(articles):
    """Merge common provenance and long syndicated copies, including transitive matches."""
    origins = {a.id: origin_for(a) for a in articles}
    seen = []
    for article in articles:
        words = normalize(article.text).split()
        if len(words) < 7:
            continue
        shingles = {tuple(words[i:i+4]) for i in range(len(words) - 3)}
        for prev, other in seen:
            if shingles == other or (len(words) >= 16 and len(shingles & other) / len(shingles | other) >= .85):
                before, after = origins[article.id], origins[prev]
                if before != after:
                    origins = {k: after if v == before else v for k, v in origins.items()}
        seen.append((article.id, shingles))
    return origins


class VerificationAgent(BaseAgent):
    name = "verification"
    agent_type = "utility-based"
    peas = {
        "performance": "تصنيف صحيح لحالة كل حدث (Verified / Unverified / Disputed) واحتساب المصادر المستقلة فقط",
        "environment": "الأحداث وأخبارها ومصادرها (وكالة، موثوقية)",
        "actuators": "تسجيل المواقف والأصول المستقلة وطلب متابعة الأحداث ناقصة الأدلة",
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
        origins = independent_origins(arts)
        evidence = []
        votes = defaultdict(lambda: {Stance.SUPPORT: [], Stance.CONTRADICT: []})
        for a in sorted(arts, key=lambda a: (-rel.get(a.source_id, 0), a.id)):
            stance, snippet = stance_for(ev.claim or ev.title, a)
            origin = origins[a.id]
            label = a.agency if origin == normalize(a.agency).strip() else origin
            evidence.append(Evidence(a.id, a.source_id, label, stance, snippet, a.url))
            if stance != Stance.NEUTRAL:
                votes[origin][stance].append(rel.get(a.source_id, 0.5))

        sup, con = [], []
        for d in votes.values():
            # Conflicting reports from one origin abstain on a tie.
            if len(d[Stance.SUPPORT]) > len(d[Stance.CONTRADICT]):
                sup.append(max(d[Stance.SUPPORT]))
            elif len(d[Stance.CONTRADICT]) > len(d[Stance.SUPPORT]):
                con.append(max(d[Stance.CONTRADICT]))
        sup_w, con_w = sum(sup), sum(con)
        if sup and con_w >= CONFIG.min_contra_weight:
            ev.status = Status.DISPUTED
        elif len(sup) >= CONFIG.min_independent_sources:
            ev.status = Status.VERIFIED
        else:
            ev.status = Status.UNVERIFIED

        total = sup_w + con_w
        base = sup_w / total if total else 0.0
        factor = min(1.0, len(sup) / CONFIG.min_independent_sources)
        ev.evidence = evidence
        ev.support_score = round(base * factor, 2)
        ev.independent_sources = len(sup) + len(con)
        ev.updated_at = now_iso()
        return ev

    def verify(self, event_ids: list[str] | None = None) -> dict:
        if event_ids == []:
            return {"verified": 0, "statuses": {}, "requests": []}
        by_id = {a.id: a for a in self.db.get_articles()}
        rel = {s.id: s.reliability for s in self.db.get_sources()}
        events = self.db.search_events() if event_ids is None else [self.db.get_event(i) for i in event_ids]
        statuses, requests = {}, []
        for ev in events:
            if ev is None:
                continue
            self.db.save_event(self.verify_event(ev, by_id, rel))
            statuses[ev.id] = ev.status.value
            if ev.status == Status.UNVERIFIED:
                publishers = {by_id[i].agency for i in ev.article_ids if i in by_id}
                requests.append({"event_id": ev.id, "category": ev.category,
                                 "agencies": sorted(publishers | {e.agency for e in ev.evidence})})
        return {"verified": len(statuses), "statuses": statuses, "requests": requests}

    def handle(self, msg: Message) -> dict | None:
        if msg.content.get("task") == "verify":
            return self.verify(msg.content.get("events"))
        return {"error": f"unknown task: {msg.content.get('task')}"}
