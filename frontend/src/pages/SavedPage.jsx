import { Link } from "react-router-dom";
import { useApi } from "../api";
import { useApp } from "../AppContext";
import { ErrorBox, EventCard, Loading } from "../components";

export default function SavedPage() {
  const { refreshKey, saved } = useApp();
  const events = useApi("/api/events", [refreshKey]);

  if (events.loading && !events.data) return <Loading />;
  if (events.error) return <ErrorBox error={events.error} />;
  const items = events.data.filter((e) => saved.includes(e.id));

  return (
    <>
      <p className="eyebrow">مكتبتك الشخصية</p>
      <h1 className="hero">المحفوظات<span className="dot">.</span></h1>
      <p className="muted lead">الأحداث التي حفظتها للرجوع إليها. تُحفظ في متصفحك فقط.</p>
      {items.length === 0 ? (
        <div className="empty">
          <p>لا توجد أحداث محفوظة.</p>
          <p className="muted">اضغط على أيقونة الحفظ في أي بطاقة لتظهر هنا.</p>
          <Link className="btn" to="/">تصفّح الأحداث</Link>
        </div>
      ) : (
        <section className="cards">
          {items.map((e) => <EventCard key={e.id} e={e} />)}
        </section>
      )}
    </>
  );
}