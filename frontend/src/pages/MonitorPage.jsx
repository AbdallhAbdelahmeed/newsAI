import { useState } from "react";
import { api, useApi } from "../api";
import { useApp } from "../AppContext";
import { CollectionPanel } from "../Collection";
import { ErrorBox, KV, Loading } from "../components";

function Evaluation() {
  const { showToast } = useApp();
  const [state, setState] = useState({ loading: false, data: null });

  async function run() {
    setState({ loading: true, data: null });
    try {
      setState({ loading: false, data: await api("/api/evaluation?refresh=true") });
    } catch (e) {
      showToast(e.message, true);
      setState({ loading: false, data: null });
    }
  }

  const r = state.data;
  return (
    <section className="panel">
      <p className="muted">مقارنة طرق اختيار المصادر ودقة التحقق على البيانات التجريبية. بياخد ثواني.</p>
      <button className="btn" onClick={run} disabled={state.loading}>
        {state.loading ? "جارٍ التقييم…" : "تشغيل التقييم"}
      </button>
      {r && (
        <>
          <table>
            <thead>
              <tr><th>الدورات</th><th>الطريقة</th><th>coverage</th><th>correct</th></tr>
            </thead>
            <tbody>
              {Object.entries(r.strategies).flatMap(([cycles, row]) =>
                Object.entries(row).map(([name, m]) => (
                  <tr key={cycles + name}>
                    <td className="num">{cycles}</td><td>{name}</td>
                    <td className="num">{m.coverage}</td><td className="num">{m.correct}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          <p>دقة التحقق: <b>{r.verification.correct}/{r.verification.total}</b> ({r.verification.accuracy})</p>
          <p className="muted small">{r.note} النتائج معروضة زي ما طلعت، حتى لو ACO ما تفوّقش.</p>
        </>
      )}
    </section>
  );
}

const resultNames = {
  success: "وصلت أخبار", empty: "قناة فارغة", failed: "فشل الاتصال", invalid: "محتوى غير صالح",
  rejected: "عناصر ناقصة", unknown: "سجل سابق", untested: "لم تُجرّب",
};
const pct = n => `${(n * 100).toFixed(1)}٪`;

export default function MonitorPage() {
  const { refreshKey, showToast, collection } = useApp();
  const agents = useApi("/api/agents", [refreshKey]);
  const sources = useApi("/api/sources", [refreshKey]);
  const messages = useApi("/api/messages?limit=30", [refreshKey]);

  async function reset() {
    if (!window.confirm("هيتمسح كل الأخبار والأحداث وسجل الجلب. متأكد؟")) return;
    try {
      await api("/api/reset", { method: "POST" });
      showToast("تم المسح");
      await collection.sync();
    } catch (e) { showToast(e.message, true); }
  }

  const failed = agents.error || sources.error || messages.error;
  if (failed) return <ErrorBox error={failed} />;
  if (!agents.data || !sources.data || !messages.data) return <Loading />;

  return (
    <>
      <h1>المراقبة</h1>
      <CollectionPanel />
      <h2>الـ Agents ({agents.data.length})</h2>
      <div className="cols">
        {agents.data.map((a) => (
          <section key={a.name} className="panel">
            <b>{a.name}</b> <span className="tag small">{a.type}</span>
            <details><summary>PEAS</summary><KV data={a.peas} /></details>
            <details><summary>خصائص البيئة (ODESDA)</summary><KV data={a.odesda} /></details>
          </section>
        ))}
      </div>

      <h2>المصادر وتاريخ الجلب</h2>
      <p className="muted small">
        الموثوقية تقدير تحريري للأدلة. درجة الجلب تجمع فرصة وصول أخبار قابلة للقراءة ونسبة الأخبار المفيدة،
        مع تقدير مبدئي للقنوات الجديدة. تُحتسب المحاولة الفارغة منفصلة عن فشل الاتصال.
      </p>
      <section className="panel table-wrap">
        <table className="feeds">
          <thead>
            <tr><th>المصدر</th><th>التكلفة</th><th>الموثوقية</th><th>المحاولات</th>
              <th>المقروء / المفيد</th><th>الإتاحة</th><th>العائد</th><th>الدرجة</th><th>آخر محاولة</th></tr>
          </thead>
          <tbody>
            {sources.data.map((s) => (
              <tr key={s.id}>
                <td>{s.name}<div className="muted small">{s.agency} · {s.category}</div></td>
                <td className="num">{s.cost}</td><td className="num">{pct(s.reliability)}</td>
                <td className="num">{s.attempts}</td><td className="num">{s.fetched} / {s.useful}</td>
                <td className="num">{pct(s.availability)}</td><td className="num">{pct(s.usefulness)}</td>
                <td className="num"><b>{pct(s.score)}</b></td>
                <td className={s.paused || s.last_error ? "issue" : ""}>
                  {resultNames[s.last_status] || s.last_status}
                  {s.retry_at && <div>{s.paused ? `معلّقة حتى الدورة ${s.retry_at}` : "بانتظار إعادة التجربة"}</div>}
                  {s.last_error && <details><summary>عرض السبب</summary><bdi>{s.last_error}</bdi></details>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <h2>سجل رسائل الـ Agents (KQML) — آخر {messages.data.length}</h2>
      <section className="panel table-wrap">
        <table className="log">
          <tbody>
            {messages.data.length === 0 && <tr><td className="muted">لا رسائل بعد. شغّل دورة جلب.</td></tr>}
            {messages.data.map((m, i) => (
              <tr key={i}>
                <td><span className="perf">{m.performative}</span></td>
                <td>{m.sender} → {m.receiver}</td>
                <td><details><summary>{JSON.stringify(m.content).slice(0, 76)}</summary>{JSON.stringify(m.content)}</details></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <h2>التقييم (Evaluation)</h2>
      <Evaluation />

      <h2>إدارة</h2>
      <section className="panel">
        {(collection.status?.running || collection.status?.enabled) && <p>أوقف الجدول وانتظر انتهاء الجلب قبل المسح.</p>}
        <button className="btn danger" disabled={collection.status?.running || collection.status?.enabled} onClick={reset}>مسح الأخبار والأحداث (للبدء من جديد)</button>
      </section>
    </>
  );
}
