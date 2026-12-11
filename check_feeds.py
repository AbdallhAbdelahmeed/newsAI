"""فحص روابط RSS الحقيقية قبل تشغيل وضع Live:
    python check_feeds.py                       # يفحص data/sources.live.json
    python check_feeds.py data/other.json       # ملف تاني
بيطبع لكل مصدر: عدد الأخبار + أول عنوان، أو سبب الفشل. ما بيكتبش في قاعدة البيانات."""
import json
import sys
from pathlib import Path

from madar.agents.collector import RSSFetcher
from madar.config import CONFIG
from madar.models import Source

path = Path(sys.argv[1]) if len(sys.argv) > 1 else CONFIG.live_sources_file
sources = [Source(**s) for s in json.loads(path.read_text(encoding="utf-8"))]
fetcher, ok = RSSFetcher(), 0
for s in sources:
    try:
        items = fetcher.fetch(s)
    except Exception as exc:
        print(f"[FAIL] {s.id} {s.name}: {type(exc).__name__}: {exc}")
        continue
    if items:
        ok += 1
        print(f"[ OK ] {s.id} {s.name}: {len(items)} خبر | {items[0]['title'][:60]}")
    else:
        print(f"[EMPTY] {s.id} {s.name}: اتجلب بس ما فيهش أخبار قابلة للقراءة")
print(f"\n{ok}/{len(sources)} مصدر شغال. المصادر الفاشلة ممكن تحذفها من الملف أو تسيبها (النظام بيتخطاها وبيتعلم يتجنبها).")
