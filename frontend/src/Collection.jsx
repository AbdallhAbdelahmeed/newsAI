import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useApp } from "./AppContext";
import { when } from "./components";

// The browser only observes the server scheduler. Multiple tabs never start timers for collection.
export function useCollection(bump) {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const sequence = useRef(0);
  const last = useRef();

  const sync = useCallback(async (settings) => {
    const request = ++sequence.current;
    try {
      const result = await api("/api/collection", settings ? {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(settings),
      } : undefined);
      if (request < sequence.current) return;
      const key = JSON.stringify([result.last_run?.id, result.last_run?.finished_at, result.last_run?.state]);
      if (last.current !== undefined && key !== last.current) bump();
      last.current = key;
      setStatus(result);
      setError(null);
    } catch (e) {
      if (request === sequence.current) setError(e.message);
      if (settings) throw e;
    }
  }, [bump]);

  const delay = status?.running ? 1500 : status?.enabled ? 4000 : 12000;
  useEffect(() => {
    let stopped = false, timer;
    async function poll() {
      await sync();
      if (!stopped) timer = setTimeout(poll, delay);
    }
    poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [sync, delay]);
  return { status, sync, error };
}

function Settings({ status, sync }) {
  const { showToast } = useApp();
  const [minutes, setMinutes] = useState(status.interval_minutes);
  const [budget, setBudget] = useState(status.budget);
  const [saving, setSaving] = useState(false);
  const changed = Number(minutes) !== status.interval_minutes || Number(budget) !== status.budget;

  async function save(enabled) {
    setSaving(true);
    try {
      await sync({ enabled, interval_minutes: enabled ? Number(minutes) : status.interval_minutes,
                   budget: enabled ? Number(budget) : status.budget });
      showToast(enabled ? "تم حفظ جدول الجلب" : "تم إيقاف الجدول");
    } catch (e) {
      showToast(e.message, true);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="controls" onSubmit={(ev) => { ev.preventDefault(); save(true); }}>
      <label>الفاصل بالدقائق
        <input type="number" required min="1" max="1440" value={minutes} onChange={e => setMinutes(e.target.value)} />
      </label>
      <label>ميزانية الدورة
        <input type="number" required min="1" max="100" value={budget} onChange={e => setBudget(e.target.value)} />
      </label>
      <button className="btn primary" disabled={saving || (status.enabled && !changed)}>
        {status.enabled ? "حفظ التعديلات" : "بدء الجلب التلقائي"}
      </button>
      {status.enabled && <button className="btn danger" type="button" disabled={saving} onClick={() => save(false)}>إيقاف الجدول</button>}
    </form>
  );
}

export function CollectionPanel() {
  const { collection: { status, sync, error }, live } = useApp();
  const run = status?.last_run;
  const summary = run?.summary;
  const failed = Object.values(summary?.per_source || {}).filter(s => s.error).length;
  return (
    <section className="panel collection" aria-label="الجلب التلقائي">
      <div className="collection-title">
        <h2>الجلب التلقائي</h2>
        {status && <span className={status.enabled ? "pill live" : "pill"}>
          {status.enabled ? "● مفعّل" : "متوقف"}
        </span>}
      </div>
      {error && <p role="alert">تعذّر تحديث الجدول. {error}</p>}
      {!status && !error && <p>جارٍ قراءة إعدادات الجلب…</p>}
      {status && <>
        <p className="muted small">
          {live ? "يجلب الخادم أخبار RSS الحية" : "يستخدم الخادم بيانات الديمو فقط"} حتى عند إغلاق التبويب.
          يبدأ فور التفعيل ويحسب الفاصل من نهاية آخر دورة. تُحفظ الإعدادات عند إعادة التشغيل.
        </p>
        <Settings key={[status.enabled, status.interval_minutes, status.budget].join("-")} status={status} sync={sync} />
        <div className="collection-times" aria-live="polite">
          <div><span>الدورة القادمة</span>
            <b>{status.running ? "جارٍ الجلب الآن…" : status.next_run_at ? when(status.next_run_at) : "غير مجدولة"}</b>
          </div>
          <div><span>آخر دورة {run && (run.trigger === "automatic" ? "تلقائية" : "يدوية")}</span>
            <b>{run ? when(run.finished_at) : "لم تبدأ بعد"}</b>
          </div>
          <div><span>نتيجة آخر دورة</span>
            <b>{!run ? "—" : run.state === "failed" ? "فشل التنفيذ" : run.state === "no_sources"
              ? "لا توجد قنوات متاحة ضمن الميزانية"
              : `${summary.new_articles} جديد · ${summary.updated_articles} تصحيح · ${summary.cost}/${summary.budget} تكلفة`}</b>
          </div>
        </div>
        {failed > 0 && <p className="small issue">تعذّر جلب {failed} من القنوات. راجع الأسباب في سجل المصادر.</p>}
        {status.pending_save && <p role="status">سيُحفظ التعديل فور اكتمال الدورة الجارية.</p>}
        {summary?.rounds?.length > 1 && <p className="small">طُلبت تغطية إضافية من {summary.rounds.slice(1).flatMap(r => r.selected).length} قناة ضمن نفس الميزانية.</p>}
      </>}
    </section>
  );
}
