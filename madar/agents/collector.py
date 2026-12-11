"""Agent 3: Collector — يجلب الأخبار من المصادر اللي اختارها الـ Source Selector.

نوعين من الـ fetchers:
  - DemoFetcher: لو الرابط بيبدأ بـ demo://  (أخبار تجريبية من demo_data.py)
  - RSSFetcher : لو الرابط http/https (RSS أو Atom حقيقي)
للتحويل لمصادر حقيقية: غيّر url في data/sources.json لرابط RSS حقيقي.
"""
from __future__ import annotations
import re
import urllib.error
import urllib.request
import hashlib
import re
import urllib.request
import xml.etree.ElementTree as ET
from http.cookiejar import CookieJar
from html import unescape
from html.entities import name2codepoint
from ..config import CONFIG
from ..database import Database
from ..database import Database
from ..demo_data import articles_for_source
from ..models import Article, Message, Source
from .base import BaseAgent

TAG_RE = re.compile(r"<[^>]+>")


def clean_html(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(TAG_RE.sub(" ", s or ""))).strip()


def make_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


XML_ENTITIES = {"amp", "lt", "gt", "quot", "apos"}
ENTITY_RE = re.compile(r"&([A-Za-z][A-Za-z0-9]*);")
CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
DECL_RE = re.compile(r"^\s*<\?xml[^>]*\?>", re.I)
CDATA_RE = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)


def _decode(content: bytes) -> str:
    m = re.search(rb'encoding=["\']([\w-]+)["\']', content[:200])
    for enc in ([m.group(1).decode("ascii")] if m else []) + ["utf-8", "cp1256"]:
        try:
            return content.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return content.decode("utf-8", errors="replace")


def _fix_entities(text: str) -> str:
    """الـ feeds الحقيقية أحيانًا فيها &nbsp; برّه CDATA، وده يوقّع الـ XML parser."""
    def repl(m):
        name = m.group(1)
        if name in XML_ENTITIES:
            return m.group(0)
        cp = name2codepoint.get(name)
        return f"&#{cp};" if cp else m.group(0)
    return ENTITY_RE.sub(repl, text)


def _items_from_tree(root) -> list[dict]:
    items = []
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        fields = {c.tag.split("}")[-1]: c for c in it}
        title = clean_html(fields["title"].text) if "title" in fields else ""
        body = ""
        for key in ("description", "summary", "content", "encoded"):
            if key in fields and fields[key].text:
                body = clean_html(fields[key].text)
                break
        link = ""
        if "link" in fields:
            link = (fields["link"].text or fields["link"].get("href") or "").strip()
        if title and link:
            items.append({"title": title, "text": body or title, "url": link})
    return items


def _items_by_regex(text: str) -> list[dict]:
    """خطة بديلة لو الـ XML مش سليم: نقرا الـ item و title و link بالـ regex."""
    def field(block: str, name: str) -> str:
        m = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", block, re.S | re.I)
        return CDATA_RE.sub(r"\1", m.group(1)) if m else ""
    items = []
    for m in re.finditer(r"<(item|entry)\b[^>]*>(.*?)</\1>", text, re.S | re.I):
        block = m.group(2)
        title = clean_html(field(block, "title"))
        body = clean_html(field(block, "description") or field(block, "summary") or field(block, "content"))
        link = field(block, "link").strip()
        if not link:
            h = re.search(r'<link\b[^>]*href=["\']([^"\']+)["\']', block, re.I)
            link = h.group(1).strip() if h else ""
        if title and link:
            items.append({"title": title, "text": body or title, "url": link})
    return items


def parse_feed(content: bytes) -> list[dict]:
    """يقرأ RSS 2.0 أو Atom ويرجّع [{title, text, url}]. بيتحمّل أخطاء الـ feeds الحقيقية الشائعة."""
    text = CTRL_RE.sub("", _decode(content))
    text = DECL_RE.sub("", text)
    try:
        root = ET.fromstring(_fix_entities(text).encode("utf-8"))
        return _items_from_tree(root)
    except ET.ParseError:
        return _items_by_regex(text)


class DemoFetcher:
    def fetch(self, source: Source) -> list[dict]:
        return [
            {"title": a["title"], "text": a["text"], "url": f"demo://{source.id}/{a['story_id']}"}
            for a in articles_for_source(source.id)
        ]


def use_system_trust_store() -> bool:
    """بعض المواقع (زي مصراوي) سيرفرها بيبعت سلسلة شهادات SSL ناقصة. المتصفح بيكمّلها من نظام التشغيل، لكن بايثون لا،
    فبيطلع CERTIFICATE_VERIFY_FAILED. مكتبة truststore بتخلّي بايثون يستخدم مخزن شهادات النظام (فحص الشهادة يفضل شغال)."""
    try:
        import truststore
        truststore.inject_into_ssl()
        return True
    except ImportError:
        return False


class RSSFetcher:
    _trust_ready = False

    def __init__(self):
        if not RSSFetcher._trust_ready:
            use_system_trust_store()
            RSSFetcher._trust_ready = True
                    # بعض المواقع (زي اليوم السابع) بتحوّل الطلب وتحط cookie وتتوقع نشوفها، وإلا بتدخّلنا في تحويلات لا نهائية
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def fetch(self, source: Source) -> list[dict]:
        req = urllib.request.Request(
            source.url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; MadarNews/1.0; academic project)",
                     "Accept": "application/rss+xml, application/xml, text/xml, */*"})
        for attempt in (1, 2):
            try:
                with self._opener.open(req, timeout=CONFIG.fetch_timeout) as resp:
                    return parse_feed(resp.read(2_000_000))      # سقف 2MB لحماية الذاكرة
            except (TimeoutError, urllib.error.URLError) as exc:
                timed_out = isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError)
                if attempt == 2 or not timed_out:                # نعيد المحاولة مرة واحدة لو المهلة انتهت بس
                    raise
        return []


class CollectorAgent(BaseAgent):
    name = "collector"
    agent_type = "simple reflex"
    peas = {
        "performance": "عدد الأخبار الجديدة المفيدة المجلوبة بدون تكرار وداخل الميزانية",
        "environment": "المصادر (RSS أو بيانات تجريبية) وقاعدة البيانات",
        "actuators": "حفظ الأخبار الجديدة وتسجيل نتيجة كل جلب في fetch_log",
        "sensors": "محتوى الـ feed والرابط (لاكتشاف المكرر)",
    }
    odesda = {
        "observable": "جزئي: ما نعرفش محتوى الـ feed قبل جلبه",
        "deterministic": "غير حتمي مع RSS الحقيقي (المحتوى بيتغير)، حتمي مع الديمو",
        "episodic": "episodic: كل جلب مستقل (التكرار بيتمنع بالـ id)",
        "static": "ديناميكي: المصادر بتنشر أخبار جديدة",
        "discrete": "متقطع: مصادر وأخبار منفصلة",
        "agents": "multi-agent: يستقبل من Coordinator",
    }

    def __init__(self, bus, db: Database, demo=None, rss=None):
        super().__init__(bus, db)
        self.demo = demo or DemoFetcher()
        self.rss = rss or RSSFetcher()

    def _fetcher(self, source: Source):
        return self.demo if source.url.startswith("demo://") else self.rss

    def collect(self, source_ids: list[str], run_id: int | None = None) -> dict:
        run_id = run_id or self.db.next_run_id()
        by_id = {s.id: s for s in self.db.get_sources()}
        per_source: dict[str, dict] = {}
        new_ids: list[str] = []
        for sid in source_ids:
            source = by_id.get(sid)
            if source is None:
                per_source[sid] = {"fetched": 0, "new": 0, "error": "unknown source"}
                continue
            try:
                items = self._fetcher(source).fetch(source)
            except Exception as exc:                      # مصدر واقع ما يوقفش الدورة
                per_source[sid] = {"fetched": 0, "new": 0, "error": str(exc)}
                self.db.log_fetch(run_id, sid, 0, 0)
                continue
            new = 0
            for item in items:
                art = Article(id=make_id(item["url"]), source_id=source.id, agency=source.agency,
                              title=item["title"], text=item["text"], url=item["url"],
                              category=source.category)
                if self.db.save_article(art):
                    new += 1
                    new_ids.append(art.id)
            per_source[sid] = {"fetched": len(items), "new": new, "error": None}
            self.db.log_fetch(run_id, sid, len(items), new)
        return {"run_id": run_id, "per_source": per_source, "new_articles": new_ids}

    def handle(self, msg: Message) -> dict | None:
        if msg.content.get("task") == "collect":
            return self.collect(msg.content.get("sources", []), msg.content.get("run_id"))
        return {"error": f"unknown task: {msg.content.get('task')}"}
