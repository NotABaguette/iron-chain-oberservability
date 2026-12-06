import { jDate, STATUS_LABEL } from '../fa';
import { useMeta } from '../lib/meta';

/** Last date per source with a status dot (shape + label, never colour alone). */
export function FreshnessStrip() {
  const meta = useMeta();
  if (meta.isPending) return <div className="freshness muted">وضعیت به‌روزبودن داده‌ها…</div>;
  if (meta.isError) return <div className="freshness down">وضعیت منابع داده در دسترس نیست</div>;
  return (
    <div className="freshness" aria-label="آخرین داده هر منبع">
      <span className="label">آخرین داده:</span>
      {meta.data.freshness.map((f) => (
        <span key={f.source} className="fresh-item" title={STATUS_LABEL[f.status]}>
          <span className={`dot ${f.status}`} aria-hidden="true" />
          <span>{f.name_fa}</span>
          <span>{f.last_date ? jDate(f.last_date) : 'بدون داده'}</span>
          {f.status !== 'ok' && <span className="muted">({STATUS_LABEL[f.status]})</span>}
        </span>
      ))}
    </div>
  );
}
