"""ملف مصادر الـ Live لازم يكون سليم، عشان ما نكتشفش الغلطة وقت العرض."""
import json

from madar.config import CONFIG
from madar.models import Source


def test_live_sources_file_is_valid():
    data = json.loads(CONFIG.live_sources_file.read_text(encoding="utf-8"))
    sources = [Source(**item) for item in data]            # أي حقل ناقص أو زيادة يطلّع خطأ
    assert len({s.id for s in sources}) == len(sources)   # ids غير مكررة
    assert all(s.url.startswith(("http://", "https://")) for s in sources)
    assert len({s.agency for s in sources}) >= 3           # لازم 3 وكالات على الأقل عشان الاستقلال يبقى له معنى
    assert all(s.cost >= 1 and 0 < s.reliability <= 1 for s in sources)
