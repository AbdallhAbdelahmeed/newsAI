"""Agent 4: NLP Agent — يعالج الأخبار الجديدة:
  1) يصنّف كل خبر (قسم) ويطلّع كلماته المفتاحية
  2) يجمّع الأخبار المتشابهة في "حدث" واحد (TF-IDF + cosine similarity)
  3) يستخرج الادعاء (claim) لكل حدث
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..database import Database
from ..models import Event, Message
from .base import BaseAgent

SIM_THRESHOLD = 0.25   # أقل تشابه عشان خبرين يبقوا في نفس الحدث


# ---------------- معالجة النص العربي ----------------
def normalize(text: str) -> str:
    text = re.sub(r"[\u064B-\u0652\u0640]", "", text)          # التشكيل والتطويل
    text = re.sub("[أإآ]", "ا", text)
    text = text.replace("ى", "ي").replace("ئ", "ي").replace("ؤ", "و").replace("ة", "ه")
    return re.sub(r"[^\w\s]", " ", text).lower()


STOPWORDS = {normalize(w) for w in """
من في على الي الى عن ان إن أن كان كانت هذا هذه ذلك التي الذي الذين ما لا لم لن قد مع بعد قبل
خلال حول بين او أو ثم كما بان وقال قالت هو هي ان انه انها بحسب وفق
""".split()}


def tokenize(text: str) -> list[str]:
    out = []
    for tok in normalize(text).split():
        if tok.startswith("وال") and len(tok) > 5:
            tok = tok[3:]
        elif tok.startswith("بال") and len(tok) > 5:
            tok = tok[3:]
        elif tok.startswith("ال") and len(tok) > 3:
            tok = tok[2:]
        if tok not in STOPWORDS and len(tok) > 1:
            out.append(tok)
    return out


# ---------------- التصنيف ----------------
LEXICON = {
    "economy": "بنك فائدة تضخم اسعار صادرات اقتصاد دولار بورصة استثمار ميزانية",
    "sports": "منتخب مباراة بطولة لاعب هدف فوز نادي كأس",
    "technology": "شريحة تطبيق تقنية معالجة برمجيات هاتف تكنولوجيا",
    "health": "دواء صحة تطعيم مرض مستشفى طبيب ضغط علاج",
    "science": "علماء كوكب اكتشاف فضاء بحثية نجم",
}
LEXICON = {cat: {t for w in words.split() for t in tokenize(w)} for cat, words in LEXICON.items()}


def classify(text: str, fallback: str) -> str:
    tokens = set(tokenize(text))
    scores = {cat: len(tokens & words) for cat, words in LEXICON.items()}
    best = max(scores, key=lambda c: scores[c])
    return best if scores[best] > 0 else (fallback or "general")


# ---------------- النفي (بيستخدمه الـ Verification كمان) ----------------
NEGATION = {normalize(w) for w in "نفت نفى ينفي تنفي ينفون شائعة مشككون كذبت تكذب تكذيب".split()}


def has_negation(text: str) -> bool:
    norm = normalize(text)
    return bool(NEGATION & set(norm.split())) or "لا صحه" in norm or "لا اساس" in norm


# ---------------- الـ Agent ----------------
class NLPAgent(BaseAgent):
    name = "nlp"
    agent_type = "model-based reflex"
    peas = {
        "performance": "تجميع صحيح للأخبار المتشابهة في حدث واحد، وتصنيف صحيح، وادعاء واضح لكل حدث",
        "environment": "الأخبار المخزنة والأحداث الحالية",
        "actuators": "حفظ القسم والكلمات المفتاحية وربط الخبر بحدث وإنشاء/تحديث الأحداث",
        "sensors": "نص الخبر وعنوانه ونصوص الأحداث الموجودة",
    }
    odesda = {
        "observable": "كلي تقريباً: نص الخبر كامل متاح",
        "deterministic": "حتمي: نفس الأخبار تدّي نفس الأحداث",
        "episodic": "تتابعي: الخبر الجديد بيتقارن بالأحداث القديمة",
        "static": "ديناميكي: أخبار جديدة بتوصل باستمرار",
        "discrete": "متقطع: نصوص وأحداث منفصلة",
        "agents": "multi-agent: بياخد من Collector ويسلّم للـ Verification",
    }

    def process(self) -> dict:
        all_articles = self.db.get_articles()
        by_id = {a.id: a for a in all_articles}
        new = sorted((a for a in all_articles if a.event_id is None), key=lambda a: (a.published_at, a.id))
        if not new:
            return {"processed": 0, "new_events": 0, "updated_events": 0, "events": []}

        reliability = {s.id: s.reliability for s in self.db.get_sources()}
        events = {e.id: e for e in self.db.search_events()}

        # مجموعات: كل حدث موجود + مجموعات جديدة
        groups: list[dict] = []
        for e in events.values():
            groups.append({"event_id": e.id, "text": " ".join(by_id[i].title + " " + by_id[i].text
                                                              for i in e.article_ids if i in by_id),
                           "members": []})

        texts = lambda a: a.title + " " + a.text
        vec = TfidfVectorizer(tokenizer=tokenize, lowercase=False, token_pattern=None)
        vec.fit([texts(a) for a in new] + [g["text"] for g in groups])

        for a in new:
            a.category = classify(texts(a), a.category)
            if groups:
                sims = cosine_similarity(vec.transform([texts(a)]), vec.transform([g["text"] for g in groups]))[0]
                j = int(sims.argmax())
            if groups and sims[j] >= SIM_THRESHOLD:
                groups[j]["members"].append(a)
                groups[j]["text"] += " " + texts(a)
            else:
                groups.append({"event_id": None, "text": texts(a), "members": [a]})

        # كلمات مفتاحية لكل خبر جديد
        names = vec.get_feature_names_out()
        matrix = vec.transform([texts(a) for a in new])
        for row, a in enumerate(new):
            weights = matrix[row].toarray()[0]
            a.keywords = [names[i] for i in weights.argsort()[::-1][:5] if weights[i] > 0]

        touched, new_count, upd_count = [], 0, 0
        for g in groups:
            if not g["members"]:
                continue
            ev = events.get(g["event_id"])
            members_all = ([by_id[i] for i in ev.article_ids if i in by_id] if ev else []) + g["members"]
            ids = [m.id for m in members_all]
            cat = Counter(m.category for m in members_all).most_common(1)[0][0]
            candidates = [m for m in members_all if not has_negation(m.title)] or members_all
            claim = max(candidates, key=lambda m: (reliability.get(m.source_id, 0), m.id)).title
            if ev is None:
                ev = Event(id="ev-" + hashlib.sha1(sorted(ids)[0].encode()).hexdigest()[:8], title=claim)
                new_count += 1
            else:
                upd_count += 1
            ev.claim, ev.title, ev.category, ev.article_ids = claim, claim, cat, ids
            for m in g["members"]:
                m.event_id = ev.id
                self.db.update_article(m)
            self.db.save_event(ev)
            touched.append(ev.id)
        return {"processed": len(new), "new_events": new_count, "updated_events": upd_count, "events": touched}

    def handle(self, msg: Message) -> dict | None:
        if msg.content.get("task") == "process":
            return self.process()
        return {"error": f"unknown task: {msg.content.get('task')}"}