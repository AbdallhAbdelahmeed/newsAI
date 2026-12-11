import { Fragment } from "react";
import { Link } from "react-router-dom";
import { useApp } from "./AppContext";

export const STATUS = {
  Verified: { icon: "✓", cls: "ok", hint: "مدعوم بمصادر مستقلة؛ ليس ضمانًا للحقيقة." },
  Unverified: { icon: "؟", cls: "warn", hint: "أدلة غير كافية؛ لا يعني أن الخبر كاذب." },
  Disputed: { icon: "⚠", cls: "bad", hint: "توجد أدلة متعارضة تستحق المقارنة." },
};
export const STANCE = { support: "مؤيّد", contradict: "معارض", neutral: "محايد" };

export function when(iso) {
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleString("ar-EG");
}

export function Badge({ status }) {
  const s = STATUS[status] ?? STATUS.Unverified;
  return (
    <span className={`badge ${s.cls}`} title={s.hint}>
      {s.icon} {status}
    </span>
  );
}

export function Meter({ value }) {
  return (
    <span className="meter" title={`درجة دعم الأدلة ${value}`}>
      <i style={{ width: `${Math.round(value * 100)}%` }} />
    </span>
  );
}

// React بيعمل escape للنصوص تلقائيًا، لكن الروابط لازم نتأكد إنها http/https بس
export function SafeLink({ url, children }) {
  return /^https?:\/\//i.test(url) ? (
    <a href={url} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ) : (
    <span className="muted small">مصدر تجريبي (بدون رابط حقيقي)</span>
  );
}

export const Loading = () => <p className="loading">جارٍ التحميل…</p>;
export const ErrorBox = ({ error }) => <p className="errbox">تعذّر التحميل: {error.message}</p>;

export function KV({ data }) {
  return (
    <dl className="kv">
      {Object.entries(data).map(([k, v]) => (
        <Fragment key={k}>
          <dt>{k}</dt>
          <dd>{String(v)}</dd>
        </Fragment>
      ))}
    </dl>
  );
}

export function BarRow({ label, value, max, best }) {
  return (
    <div className={`bar ${best ? "best" : ""}`}>
      <span>{label}</span>
      <span className="track">
        <i style={{ width: `${max ? (value / max) * 100 : 0}%` }} />
      </span>
      <b>{value}</b>
    </div>
  );
}

export function LineChart({ values }) {
  const W = 460, H = 170, P = 30;
  const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
  const x = (i) => P + (W - 2 * P) * (values.length === 1 ? 0.5 : i / (values.length - 1));
  const y = (v) => H - P - (H - 2 * P) * ((v - min) / span);
  const points = values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="تحسّن أفضل جودة عبر التكرارات">
      <line className="axis" x1={P} y1={H - P} x2={W - P} y2={H - P} />
      <line className="axis" x1={P} y1={P} x2={P} y2={H - P} />
      <polyline className="line" points={points} />
      {values.map((v, i) => (
        <circle key={i} className="dot" r="2.5" cx={x(i)} cy={y(v)} />
      ))}
      <text className="lbl" x={P + 4} y={P - 8}>{max}</text>
      <text className="lbl" x={P + 4} y={H - 10}>{min}</text>
      <text className="lbl" x={W - P} y={H - 10} textAnchor="end">iteration {values.length}</text>
    </svg>
  );
}

export function BookmarkButton({ id, className = "save" }) {
  const { saved, toggleSaved } = useApp();
  const on = saved.includes(id);
  return (
    <button
      type="button"
      className={`${className} ${on ? "on" : ""}`}
      aria-pressed={on}
      aria-label={on ? "إزالة من المحفوظات" : "حفظ الحدث"}
      title={on ? "إزالة من المحفوظات" : "حفظ الحدث"}
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        toggleSaved(id);
      }}
    >
      <svg viewBox="0 0 24 24" width="18" height="18" fill={on ? "currentColor" : "none"} stroke="currentColor"
           strokeWidth="1.8" strokeLinejoin="round" aria-hidden="true">
        <path d="M6 3h12v18l-6-4-6 4z" />
      </svg>
    </button>
  );
}

export function EventCard({ e }) {
  return (
    <article className="card">
      <BookmarkButton id={e.id} />
      <h3>
        <Link className="cardlink" to={`/event/${encodeURIComponent(e.id)}`}>{e.title}</Link>
      </h3>
      <div className="meta">
        <Badge status={e.status} />
        <span className="tag">{e.category}</span>
        <span>مصادر مستقلة: <b>{e.independent_sources}</b></span>
        <span>أخبار: {e.articles}</span>
        <span>الدعم <Meter value={e.support_score} /></span>
        <span>{when(e.updated_at)}</span>
      </div>
    </article>
  );
}