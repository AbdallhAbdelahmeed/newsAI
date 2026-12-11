# تعليمات لأي أداة AI (Claude / ChatGPT / Cursor / Codex...) لتشغيل المشروع

مشروع **مدار**: منصة Multi-Agent للتحقق من الأخبار (Python + FastAPI + React). هدفك: تشغيله على جهاز المستخدم.
اقرأ `README.md` للتفاصيل. هذه الخطوات كافية للتشغيل:

## التشغيل (يحتاج Python 3.11+ فقط، الواجهة مبنية جاهزة في `frontend/dist`)
```bash
python -m venv .venv
# Windows PowerShell:  .venv\Scripts\Activate.ps1      |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q          # المفروض كله passed
python run.py                # ثم افتح http://127.0.0.1:8000  واضغط "تشغيل دورة جلب" عدة مرات
```
- الوضع الحي (RSS حقيقي، يحتاج إنترنت): `python check_feeds.py` ثم `python run.py --live`
- لو عدّلت الواجهة: `cd frontend && npm install && npm run build` (Node 20.19+ أو 22.12+)، ثم أعد تشغيل `python run.py`.

## قواعد للتعديل
- لا تضف مكتبات إلا لو لازم. الباكند stdlib + scikit-learn + FastAPI، والواجهة React + Vite بدون مكتبات رسم.
- الإعدادات كلها في `madar/config.py` (معاملات ACO، حد التحقق، المسارات).
- كل agent في `madar/agents/` ويرث من `BaseAgent`، ويتواصلون بس عبر `MessageBus` (رسائل KQML-style).
- بعد أي تعديل شغّل `python -m pytest -q`. وبعد تعديل تعريف agent شغّل `python make_docs.py` لتحديث `docs/PEAS_ODESDA.md`.
- لا ترفع `.venv` ولا `data/*.db` ولا `node_modules` (موجودين في `.gitignore`).
