import { useState } from "react";
import { api, useApi } from "../api";
import { useApp } from "../AppContext";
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

export default function MonitorPage() {
  const { refreshKey, bump, showToast } = useApp();
  const agents = useApi("/api/agents", [refreshKey]);
  const sources = useApi("/api/sources", [refreshKey]);
  const messages = useApi("/api/messages?limit=30", [refreshKey]);

  async function reset() {
    if (!window.confirm("هيتمسح كل الأخبار والأحداث وسجل الجلب. متأكد؟")) return;
    await api("/api/reset", { method: "POST" });
    showToast("تم المسح");
    bump();
  }

  const failed = agents.error || sources.error || messages.error;
  if (failed) return <ErrorBox error={failed} />;
  if (!agents.data || !sources.data || !messages.data) return <Loading />;

  return (
    <>
      <h1>المراقبة</h1>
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
      <section className="panel">
        <table>
          <thead>
            <tr><th>المصدر</th><th>الوكالة</th><th>القسم</th><th>التكلفة</th><th>الموثوقية</th><th>جُلب</th><th>مفيد</th></tr>
          </thead>
          <tbody>
            {sources.data.map((s) => (
              <tr key={s.id}>
                <td>{s.name}</td><td>{s.agency}</td><td>{s.category}</td>
                <td className="num">{s.cost}</td><td className="num">{s.reliability}</td>
                <td className="num">{s.fetched}</td><td className="num">{s.useful}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <h2>سجل رسائل الـ Agents (KQML) — آخر {messages.data.length}</h2>
      <section className="panel">
        <table className="log">
          <tbody>
            {messages.data.length === 0 && <tr><td className="muted">لا رسائل بعد. شغّل دورة جلب.</td></tr>}
            {messages.data.map((m, i) => (
              <tr key={i}>
                <td><span className="perf">{m.performative}</span></td>
                <td>{m.sender} → {m.receiver}</td>
                <td>{JSON.stringify(m.content).slice(0, 90)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <h2>التقييم (Evaluation)</h2>
      <Evaluation />

      <h2>إدارة</h2>
      <section className="panel">
        <button className="btn danger" onClick={reset}>مسح الأخبار والأحداث (للبدء من جديد)</button>
      </section>
    </>
  );
}