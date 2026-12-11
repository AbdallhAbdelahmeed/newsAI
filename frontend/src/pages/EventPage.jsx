import { Link, useParams } from "react-router-dom";
import { useApi } from "../api";
import { useApp } from "../AppContext";
import { Badge, BookmarkButton, ErrorBox, Loading, Meter, SafeLink, STANCE, STATUS, when } from "../components";

function EvidenceGroup({ stance, items }) {
  if (!items.length) return null;
  return (
    <>
      <h2>{STANCE[stance]} ({items.length})</h2>
      {items.map((x, i) => (
        <div key={i} className={`ev ${x.stance}`}>
          <div className="who">
            {x.source} <span className="muted small">— {x.agency}</span>
          </div>
          <p>{x.snippet}</p>
          <SafeLink url={x.url}>فتح المصدر ↗</SafeLink>
        </div>
      ))}
    </>
  );
}

export default function EventPage() {
  const { id } = useParams();
  const { refreshKey } = useApp();
  const { data: e, error, loading } = useApi(`/api/events/${encodeURIComponent(id)}`, [refreshKey]);

  if (loading && !e) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  const group = (s) => e.evidence.filter((x) => x.stance === s);

  return (
    <>
      <p><Link to="/">← كل الأحداث</Link></p>
      <h1>{e.claim || e.title}</h1>
      <div className="meta">
        <Badge status={e.status} />
        <span className="tag">{e.category}</span>
        <span>آخر تحديث: {when(e.updated_at)}</span>
        <BookmarkButton id={e.id} className="save inline" />
      </div>
      <section className="panel">
        <p><b>معنى الحالة:</b> {STATUS[e.status].hint}</p>
        <p>المصادر المستقلة: <b>{e.independent_sources}</b> — النسخ عن وكالة واحدة لا تُحسب مصادر مستقلة.</p>
        <p>درجة دعم الأدلة: <Meter value={e.support_score} /> <b>{e.support_score}</b></p>
      </section>
      <EvidenceGroup stance="support" items={group("support")} />
      <EvidenceGroup stance="contradict" items={group("contradict")} />
      <EvidenceGroup stance="neutral" items={group("neutral")} />
    </>
  );
}