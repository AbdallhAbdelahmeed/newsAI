"""تشغيل المشروع:
    python run.py          # وضع تجريبي (demo): بيانات مصطنعة، بدون إنترنت
    python run.py --live   # وضع حي (live): RSS حقيقي من data/sources.live.json، يحتاج إنترنت
ثم افتح  http://127.0.0.1:8000
"""
import argparse

import uvicorn

from madar.api.main import create_app

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="استخدم مصادر RSS الحقيقية وقاعدة بيانات منفصلة")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    app = create_app(mode="live" if args.live else "demo")
    uvicorn.run(app, host="127.0.0.1", port=args.port)
