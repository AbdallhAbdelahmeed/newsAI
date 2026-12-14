import { useState } from "react";
import { useApi } from "../api";
import { useApp } from "../AppContext";
import { BarRow, ErrorBox, LineChart, Loading } from "../components";

export default function AcoPage() {
  const { refreshKey } = useApp();
  const [budget, setBudget] = useState("");
  const [alpha, setAlpha] = useState("");
  const [beta, setBeta] = useState("");
  const [seed, setSeed] = useState("");
  const [query, setQuery] = useState("");

  const aco = useApi(`/api/aco${query}`, [refreshKey]);
  const sources = useApi("/api/sources", [refreshKey]);

  const run = () => {
    const p = new URLSearchParams();
    if (budget) p.set("budget", budget);
    if (seed) p.set("seed", seed);
    if (alpha) p.set("alpha", alpha);
    if (beta) p.set("beta", beta);
    const s = p.toString();
    setQuery(s ? `?${s}` : "");
  };

  const r = aco.data;
  const byId = Object.fromEntries((sources.data ?? []).map((s) => [s.id, s]));
  let util = [], tau = [], maxU = 0, maxT = 0;
  if (r) {
    util = [
      ["ACO", r.utility, true],
      ...(r.optimal_utility == null ? [] : [["الأمثل", r.optimal_utility, false]]),
      ...Object.entries(r.baselines).map(([k, v]) => [k, v.utility, false]),
    ];
    maxU = Math.max(...util.map((u) => u[1]));
    tau = Object.entries(r.pheromone).sort((a, b) => b[1] - a[1]);
    maxT = Math.max(...tau.map((t) => t[1]));
  }

  return (
    <>
      <h1>تجربة ACO — اختيار المصادر</h1>
      <p className="muted">
        النمل بيبني مجموعات مصادر داخل الميزانية، والـ pheromone بيتراكم على المصادر اللي بتطلع في حلول أحسن.
        التجربة تقارن القنوات المتاحة بميزانية واحدة دون جلب أخبار أو تخصيص ميزانية للمتابعة وتجربة القنوات.
      </p>
      <form className="controls" onSubmit={e => { e.preventDefault(); run(); }}>
        <label>الميزانية
          <input type="number" min="1" max="100" placeholder="الافتراضي" value={budget} onChange={(e) => setBudget(e.target.value)} />
        </label>
        <label>Seed
          <input type="number" min="0" placeholder="الافتراضي" value={seed} onChange={(e) => setSeed(e.target.value)} />
        </label>
        <label>ألفا · أثر النمل
          <input type="number" min="0" max="5" step="0.1" placeholder="1" value={alpha} onChange={e => setAlpha(e.target.value)} />
        </label>
        <label>بيتا · العائد
          <input type="number" min="0" max="5" step="0.1" placeholder="2" value={beta} onChange={e => setBeta(e.target.value)} />
        </label>
        <button className="btn primary" type="submit">تشغيل ACO</button>
      </form>

      {aco.loading && !r && <Loading />}
      {aco.error && <ErrorBox error={aco.error} />}
      {r && (
        <>
          <div className="cols">
            <section className="panel">
              <h2 style={{ marginTop: 0 }}>المصادر المختارة</h2>
              <div className="chips">
                {r.selected.map((id) => (
                  <span key={id} className="chip">{byId[id]?.name ?? id} · تكلفة {byId[id]?.cost}</span>
                ))}
              </div>
              <p className="muted small">التكلفة {r.cost} من ميزانية {r.budget} · الجودة {r.utility}</p>
            </section>
            <section className="panel">
              <h2 style={{ marginTop: 0 }}>مقارنة الجودة (نفس الدالة)</h2>
              {util.map(([label, value, best]) => (
                <BarRow key={label} label={label} value={value} max={maxU} best={best} />
              ))}
              {r.optimal_skipped && <p className="small issue">{r.optimal_skipped}</p>}
              <p className="muted small">
                الأعلى أفضل. الجودة = قيمة المصادر مع خصم نسخ نفس الوكالة ومكافأة تنوّع الأقسام.
              </p>
            </section>
          </div>
          <section className="panel">
            <h2 style={{ marginTop: 0 }}>تحسّن أفضل جودة عبر التكرارات</h2>
            <LineChart values={r.trace} />
          </section>
          <section className="panel">
            <h2 style={{ marginTop: 0 }}>الـ pheromone على كل مصدر</h2>
            {tau.map(([id, v]) => (
              <BarRow key={id} label={byId[id]?.name ?? id} value={v} max={maxT} best={r.selected.includes(id)} />
            ))}
          </section>
          <section className="panel">
            <h2 style={{ marginTop: 0 }}>معاملات التجربة</h2>
            <table>
              <tbody>
                {Object.entries(r.params).map(([k, v]) => (
                  <tr key={k}><th>{k}</th><td className="num">{String(v)}</td></tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
    </>
  );
}
