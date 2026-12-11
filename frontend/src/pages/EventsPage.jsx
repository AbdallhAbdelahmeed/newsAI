import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useApi } from "../api";
import { useApp } from "../AppContext";
import { Badge, ErrorBox, EventCard, Loading, STATUS } from "../components";

export default function EventsPage() {
  const { refreshKey } = useApp();
  const [params, setParams] = useSearchParams();   // الفلاتر محفوظة في الرابط، فالرجوع للصفحة بيحافظ عليها
  const q = params.get("q") ?? "";
  const category = params.get("category") ?? "";
  const status = params.get("status") ?? "";
  const [text, setText] = useState(q);

  const setFilter = (key, value) =>
    setParams((prev) => {
      const p = new URLSearchParams(prev);
      if (value) p.set(key, value);
      else p.delete(key);
      return p;
    }, { replace: true });

  // بحث بعد ما المستخدم يوقف كتابة 250ms
  useEffect(() => {
    const t = setTimeout(() => text !== q && setFilter("q", text), 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text]);

  const stats = useApi("/api/stats", [refreshKey]);
  const cats = useApi("/api/categories", [refreshKey]);
  const events = useApi(`/api/events?${new URLSearchParams({ q, category, status })}`, [refreshKey]);

  const resetFilters = () => {
    setText("");
    setParams({}, { replace: true });
  };

  return (
    <>
      <p className="eyebrow">رؤية أوسع لكل خبر</p>
      <h1 className="hero">الأخبار، مع الأدلة<span className="dot">.</span></h1>
      <p className="muted lead">كل بطاقة = حدث واحد تجمّعت فيه الأخبار المتشابهة، مع حالة التحقق من مصادره.</p>

      {stats.data && (
        <>
          <section className="stats">
            <div className="stat"><b>{stats.data.events}</b><span>حدث في مدار</span></div>
            <div className="stat"><b>{stats.data.articles}</b><span>خبر تم جمعه</span></div>
            <div className="stat"><b>{stats.data.sources}</b><span>مصدر</span></div>
            <div className="stat"><b>{stats.data.cycles}</b><span>دورة جلب</span></div>
          </section>
          <section className="legend">
            {Object.keys(STATUS).map((s) => (
              <span key={s}>
                <Badge status={s} /> {stats.data.by_status[s]} — {STATUS[s].hint}
              </span>
            ))}
          </section>
        </>
      )}

      <form className="searchbar" onSubmit={(ev) => { ev.preventDefault(); setFilter("q", text); }}>
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8"
             strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" /></svg>
        <input type="search" placeholder="عن أي موضوع تبحث اليوم؟" aria-label="بحث" value={text}
               onChange={(ev) => setText(ev.target.value)} />
        <button className="btn primary" type="submit">بحث</button>
      </form>

      <section className="filters">
        <select aria-label="القسم" value={category} onChange={(e) => setFilter("category", e.target.value)}>
          <option value="">كل الأقسام</option>
          {cats.data?.map((c) => (
            <option key={c.name} value={c.name}>{c.name} ({c.count})</option>
          ))}
        </select>
        <select aria-label="الحالة" value={status} onChange={(e) => setFilter("status", e.target.value)}>
          <option value="">كل الحالات</option>
          {Object.keys(STATUS).map((s) => <option key={s}>{s}</option>)}
        </select>
      </section>

      {events.loading && !events.data && <Loading />}
      {events.error && <ErrorBox error={events.error} />}
      {events.data && events.data.length === 0 && (
        <div className="empty">
          {stats.data?.events === 0 ? (
            <>
              <p>لا توجد أحداث بعد.</p>
              <p className="muted">اضغط «تشغيل دورة جلب» ليبدأ النظام في جمع الأخبار والتحقق منها.</p>
            </>
          ) : (
            <>
              <p>لا توجد نتائج.</p>
              <p className="muted">عدّل البحث أو الفلاتر.</p>
              <button className="btn" onClick={resetFilters}>إعادة البحث</button>
            </>
          )}
        </div>
      )}
      <section className="cards">
        {events.data?.map((e) => <EventCard key={e.id} e={e} />)}
      </section>
    </>
  );
}