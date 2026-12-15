import { useCallback, useEffect, useRef, useState } from "react";
import { HashRouter, Link, Route, Routes, useLocation } from "react-router-dom";
import { api, useApi } from "./api";
import { AppContext, useApp } from "./AppContext";
import { useCollection } from "./Collection";
import EventsPage from "./pages/EventsPage.jsx";
import EventPage from "./pages/EventPage.jsx";
import AcoPage from "./pages/AcoPage.jsx";
import MonitorPage from "./pages/MonitorPage.jsx";
import SavedPage from "./pages/SavedPage.jsx";

const ICONS = {
  events: <path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z" />,
  aco: <path d="M12 3a3 3 0 100 6 3 3 0 000-6zM5 15a3 3 0 100 6 3 3 0 000-6zM19 15a3 3 0 100 6 3 3 0 000-6zM10.5 8.5L6.5 15M13.5 8.5l4 6.5M8 18h8" />,
  monitor: <path d="M3 12h4l3-8 4 16 3-8h4" />,
  saved: <path d="M6 3h12v18l-6-4-6 4z" />,
};
function Icon({ name }) {
  return (
    <svg viewBox="0 0 24 24" className="ico" fill="none" stroke="currentColor" strokeWidth="1.8"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICONS[name]}
    </svg>
  );
}

function Sidebar() {
  const { pathname } = useLocation();
  const { saved } = useApp();
  const items = [
    ["/", "الأحداث", "events", pathname === "/" || pathname.startsWith("/event")],
    ["/saved", "المحفوظات", "saved", pathname.startsWith("/saved"), saved.length],
    ["/aco", "تجربة ACO", "aco", pathname.startsWith("/aco")],
    ["/monitor", "المراقبة", "monitor", pathname.startsWith("/monitor")],
  ];
  return (
    <aside className="side">
      <Link className="brand" to="/">
        <span className="logo">مَدار</span>
        <small>SMART NEWS</small>
      </Link>
      <nav>
        <p className="navlabel">مساحة المعرفة</p>
        {items.map(([to, label, icon, active, count]) => (
          <Link key={to} to={to} className={active ? "active" : ""}>
            <Icon name={icon} />
            {label}
            {count !== undefined && <span className="count">{count}</span>}
          </Link>
        ))}
      </nav>
      <p className="tagline">الأخبار في سياقها</p>
    </aside>
  );
}

function Topbar({ busy, runCycle, live }) {
  const { pathname } = useLocation();
  const { theme, toggleTheme, collection } = useApp();
  const page = pathname.startsWith("/event") ? "تفاصيل الحدث"
    : pathname.startsWith("/aco") ? "تجربة ACO"
    : pathname.startsWith("/monitor") ? "المراقبة"
    : pathname.startsWith("/saved") ? "المحفوظات" : "الأحداث";
  const today = new Date().toLocaleDateString("ar-EG", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return (
    <header className="topbar">
      <div className="crumbs">مدار <i>/</i> <b>{page}</b></div>
      <div className="topright">
        <span className={`pill ${live ? "live" : ""}`}>{live ? "● بيانات حية (RSS)" : "● بيانات تجريبية"}</span>
        <span className="date">{today}</span>
        <button className="btn iconbtn" onClick={toggleTheme} aria-label="تبديل الوضع الداكن" title={theme === "dark" ? "الوضع الفاتح" : "الوضع الداكن"}>
          {theme === "dark" ? "☀" : "☾"}
        </button>
        <Link to="/monitor" className={`btn auto-link ${collection.status?.enabled ? "on" : ""}`}>
          <svg className="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
            <path d="M21 12a9 9 0 1 1-3-6.7L21 8m0-6v6h-6M12 7v5l3 2"/>
          </svg>
          {collection.status?.enabled ? `تلقائي كل ${collection.status.interval_minutes} د` : "الجلب التلقائي"}
        </Link>
        <button className="btn primary" onClick={runCycle} disabled={busy}>
          {busy ? "جارٍ الجلب…" : "تشغيل دورة جلب"}
        </button>
      </div>
    </header>
  );
}

export default function App() {
  const [refreshKey, setRefreshKey] = useState(0);
  const [toast, setToast] = useState(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef();
  const stats = useApi("/api/stats", [refreshKey]);   // لمعرفة الوضع: تجريبي أم حي
  const live = stats.data?.mode === "live";

  // المحفوظات والثيم: تفضيلات للمستخدم في المتصفح فقط (الوصول للتخزين ممكن يفشل، فكله داخل try)
  const [saved, setSaved] = useState(() => {
    try { const v = JSON.parse(localStorage.getItem("madar-saved")); return Array.isArray(v) ? v : []; } catch { return []; }
  });
  const [theme, setTheme] = useState(() => {
    try { return localStorage.getItem("madar-theme") === "dark" ? "dark" : "light"; } catch { return "light"; }
  });
  useEffect(() => { try { localStorage.setItem("madar-saved", JSON.stringify(saved)); } catch { /* ignore */ } }, [saved]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("madar-theme", theme); } catch { /* ignore */ }
  }, [theme]);
  const toggleSaved = useCallback((id) => setSaved((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id])), []);
  const toggleTheme = useCallback(() => setTheme((t) => (t === "dark" ? "light" : "dark")), []);

  const showToast = useCallback((msg, error = false) => {
    setToast({ msg, error });
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setToast(null), 3500);
  }, []);
  const bump = useCallback(() => setRefreshKey((k) => k + 1), []);

  const collection = useCollection(bump);

  async function runCycle() {
    setBusy(true);
    try {
      const r = await api("/api/cycle", { method: "POST" });
      showToast(`دورة ${r.run_id}: ${r.new_articles} خبر جديد · ${r.events_touched} حدث تحدّث`);
      await collection.sync();
    } catch (e) {
      showToast(e.message, true);
    }
    setBusy(false);
  }

  return (
    <AppContext.Provider value={{ refreshKey, bump, showToast, saved, toggleSaved, theme, toggleTheme, collection, live }}>
      <HashRouter>
        <div className="shell">
          <Sidebar />
          <div className="content">
            <Topbar busy={busy || collection.status?.running} runCycle={runCycle} live={live} />
            <main>
              <Routes>
                <Route path="/" element={<EventsPage />} />
                <Route path="/event/:id" element={<EventPage />} />
                <Route path="/saved" element={<SavedPage />} />
                <Route path="/aco" element={<AcoPage />} />
                <Route path="/monitor" element={<MonitorPage />} />
                <Route path="*" element={<p className="empty">الصفحة غير موجودة.</p>} />
              </Routes>
            </main>
            <footer className="foot">
              {live
                ? "الأخبار من مصادر RSS حقيقية، والتحقق آلي وتقريبي لأغراض أكاديمية. حالة Verified لا تعني ضمان الحقيقة."
                : "البيانات الحالية تجريبية (synthetic) لأغراض العرض الأكاديمي. حالة Verified لا تعني ضمان الحقيقة."}
            </footer>
          </div>
        </div>
      </HashRouter>
      <div id="toast" className={toast ? `show${toast.error ? " err" : ""}` : ""} role="status" aria-live="polite">
        {toast?.msg}
      </div>
    </AppContext.Provider>
  );
}
