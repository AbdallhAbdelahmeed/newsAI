"""Agent 4: NLP Agent — يعالج الأخبار الجديدة:
  1) يصنّف كل خبر (قسم) ويطلّع كلماته المفتاحية
  2) يجمّع الأخبار المتشابهة في "حدث" واحد (TF-IDF + cosine similarity)
  3) يستخرج الادعاء (claim) لكل حدث
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from datetime import datetime, timedelta, timezone

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..config import CONFIG
from ..models import Event, Message
from .base import BaseAgent

SIM_THRESHOLD = CONFIG.similarity_threshold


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


# Conservative aliases for common Arabic news phrasing. Keep opposite verbs distinct.
ALIASES = {
    normalize(word): normalize(root) for root, forms in {
        "جديد": "جديدا جديدة",
        "كوكب": "كوكبا",
        "زيادة": "ارتفاع ارتفع ارتفعت ترتفع يرتفع رفع يرفع ترفع لزيادة بارتفاع",
        "انخفاض": "تراجع هبوط انخفض انخفضت يخفض خفض تخفيض",
        "سعر": "أسعار تكلفة",
        "وقود": "بنزين",
        "فوز": "فاز يفوز توج تتويج بتتويج",
        "اكتشاف": "يكتشف يكتشفون اكتشف اكتشفوا",
        "قرار": "تقرر قررت يقرر قرر",
        "تطعيم": "تلقيح لقاح",
    }.items() for word in forms.split()
}


def tokenize(text: str) -> list[str]:
    out = []
    for tok in normalize(text).split():
        if tok in STOPWORDS:
            continue
        if tok.startswith("وال") and len(tok) > 5:
            tok = tok[3:]
        elif tok.startswith("بال") and len(tok) > 5:
            tok = tok[3:]
        elif tok.startswith("لل") and len(tok) > 4:
            tok = tok[2:]
        elif tok.startswith("ال") and len(tok) > 3:
            tok = tok[2:]
        if tok not in STOPWORDS and len(tok) > 1:
            out.append(ALIASES.get(tok, tok))
    return out


PLACES = set(tokenize("مصر تونس لبنان سوريا ليبيا الأردن المغرب العراق السودان الجزائر السعودية الكويت الإمارات قطر"))
TENTATIVE = re.compile(r"\b(?:تناقش|يدرس|تدرس|بحث|يناقش|دراسه|احتمال|ربما|توقعات|هل|يتداول)\b")


def tentative(text):
    return "؟" in text or "?" in text or bool(TENTATIVE.search(normalize(text)))


@lru_cache(maxsize=1)
def local_encoder(directory):
    """Optional offline sentence embeddings, never download a model during collection."""
    if not Path(directory).is_dir():
        raise ValueError("MADAR_EMBEDDING_MODEL must point to a local model directory")
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RuntimeError("Install sentence-transformers to use MADAR_EMBEDDING_MODEL") from exc
    return SentenceTransformer(directory, local_files_only=True, trust_remote_code=False)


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
    return best if scores[best] and list(scores.values()).count(scores[best]) == 1 else (fallback or "general")


# ---------------- النفي (بيستخدمه الـ Verification كمان) ----------------
NEGATION = {normalize(w) for w in "نفت نفى ينفي تنفي ينفون شائعة مشككون كذبت تكذب تكذيب".split()}


def has_negation(text: str) -> bool:
    norm = normalize(text)
    return (bool(NEGATION & set(norm.split())) or "لا صحه" in norm or "لا اساس" in norm
            or bool(re.search(r"\b(?:لم|لن) (?:يتم|تحدث|يحدث|ترفع|تصدر|يصدر|تقرر|تقر|يرفع)\b", norm)))


def _date(article):
    try:
        ts = datetime.fromisoformat(article.published_at)
        return ts.astimezone(timezone.utc) if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def _compatible(a, b):
    left, right = _date(a), _date(b)
    if left and right and abs(left - right) > timedelta(hours=CONFIG.cluster_hours):
        return False
    p1, p2 = (PLACES.intersection(tokenize(m.title)) for m in (a, b))
    return not (p1 and p2 and p1.isdisjoint(p2))


# ---------------- الـ Agent ----------------
class NLPAgent(BaseAgent):
    name = "nlp"
    agent_type = "model-based reflex"
    peas = {
        "performance": "تجميع صحيح للأخبار المتشابهة في حدث واحد، وتصنيف صحيح، وادعاء واضح لكل حدث",
        "environment": "الأخبار المخزنة والأحداث الحالية",
        "actuators": "حفظ القسم والكلمات المفتاحية وربط الخبر بحدث وإنشاء/تحديث الأحداث",
        "sensors": "العنوان والنص وتاريخ النشر والموقع والكلمات المتكافئة",
    }
    odesda = {
        "observable": "كلي تقريباً: نص الخبر كامل متاح",
        "deterministic": "حتمي: نفس الأخبار تدّي نفس الأحداث",
        "episodic": "تتابعي: الخبر الجديد بيتقارن بالأحداث القديمة",
        "static": "ديناميكي: أخبار جديدة بتوصل باستمرار",
        "discrete": "متقطع: نصوص وأحداث منفصلة",
        "agents": "multi-agent: بياخد من Collector ويسلّم للـ Verification",
    }

    def __init__(self, bus, db, encoder=None):
        super().__init__(bus, db)
        self.encoder = encoder
        if self.encoder is None and CONFIG.embedding_model:
            self.encoder = local_encoder(CONFIG.embedding_model)

    def process(self) -> dict:
        articles = self.db.get_articles()
        pending = [a for a in articles if a.event_id is None and not a.ignored]
        result = {"processed": 0, "ignored": 0, "new_events": 0, "updated_events": 0, "events": []}
        if not pending:
            return result

        def text(a):
            return f"{a.title} {a.text}"

        for a in pending:
            if not tokenize(text(a)):
                a.ignored = True
                self.db.update_article(a)
                result["ignored"] += 1
        new = sorted((a for a in pending if not a.ignored), key=lambda a: (a.published_at, a.id))
        by_id = {a.id: a for a in articles}
        reliability = {s.id: s.reliability for s in self.db.get_sources()}
        events = {e.id: e for e in self.db.search_events(include_evidence=False)}
        groups = {}
        dirty = set()
        for e in events.values():
            # A corrected article has been detached. Rebuild both affected groups.
            group = [by_id[i] for i in e.article_ids if i in by_id and by_id[i].event_id == e.id]
            if len(group) != len(e.article_ids):
                dirty.add(e.id)
            groups[e.id] = group

        if new:
            # Vectorize once. Each row is compared only to earlier eligible articles.
            dates = [d for a in new if (d := _date(a))]
            span = timedelta(hours=CONFIG.cluster_hours)
            lo, hi = (min(dates), max(dates)) if dates else (None, None)
            old = []
            for old_article in articles:
                if old_article.event_id not in groups:
                    continue
                ts = _date(old_article)
                if not lo or not ts or (lo - ts <= span and ts - hi <= span):
                    old.append(old_article)
            corpus = old + new
            vec = TfidfVectorizer(tokenizer=tokenize, lowercase=False, token_pattern=None)
            matrix = vec.fit_transform([text(a) for a in corpus])
            names = vec.get_feature_names_out()
            embeddings = None
            if self.encoder is not None:
                embeddings = self.encoder.encode([text(a)[:1200] for a in corpus],
                                                 normalize_embeddings=True, show_progress_bar=False)
            for idx, a in enumerate(new, len(old)):
                a.category = classify(text(a), a.category)
                row = matrix[idx]
                a.keywords = [str(names[row.indices[i]]) for i in row.data.argsort()[::-1][:5]]
                match = None
                if idx:
                    sims = cosine_similarity(row, matrix[:idx])[0]
                    if embeddings is not None:
                        semantic = embeddings[:idx] @ embeddings[idx]
                        for j in (semantic >= CONFIG.embedding_threshold).nonzero()[0]:
                            sims[j] = max(sims[j], semantic[j])
                    for j in sims.argsort()[::-1]:
                        if sims[j] < SIM_THRESHOLD:
                            break
                        other = corpus[j]
                        anchor = groups[other.event_id][0]
                        if _compatible(a, other) and _compatible(a, anchor):
                            match = other.event_id
                            break
                if not match:
                    match = "ev-" + hashlib.sha1(a.id.encode()).hexdigest()[:8]
                    # The article that gave a group its ID may now describe a different story.
                    if groups.get(match):
                        match += "-" + hashlib.sha1(text(a).encode()).hexdigest()[:8]
                    groups[match] = []
                groups[match].append(a)
                dirty.add(match)
                a.event_id = match
                self.db.update_article(a)

        for eid in sorted(dirty):
            members = groups[eid]
            if not members:
                self.db.delete_event(eid)
                continue
            ev = events.get(eid) or Event(id=eid, title="")
            result["updated_events" if eid in events else "new_events"] += 1
            positive = [m for m in members if not has_negation(m.title)]
            candidates = [m for m in positive if not tentative(m.title)] or positive or members
            headline = max(candidates, key=lambda m: (reliability.get(m.source_id, 0), m.id)).title
            ev.claim = ev.title = headline
            ev.category = Counter(m.category for m in members).most_common(1)[0][0]
            ev.article_ids = [m.id for m in members]
            self.db.save_event(ev)
            result["events"].append(ev.id)
        result["processed"] = len(new)
        return result

    def handle(self, msg: Message) -> dict | None:
        if msg.content.get("task") == "process":
            return self.process()
        return {"error": f"unknown task: {msg.content.get('task')}"}
