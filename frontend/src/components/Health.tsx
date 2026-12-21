import { HEALTH_BADGE, HEALTH_ICON, HEALTH_LABEL, JOB_STATUS_LABEL, num, pct } from '../fa';

/** Status of a source, check or run: icon + word (+ colour), never colour alone. */
export function HealthBadge({ status, label }: { status: string; label?: string }) {
  const icon = HEALTH_ICON[status] ?? '•';
  return (
    <span className={`badge health ${HEALTH_BADGE[status] ?? ''}`}>
      <span aria-hidden="true">{icon}</span> {label ?? HEALTH_LABEL[status] ?? status}
    </span>
  );
}

const JOB_HEALTH: Record<string, string> = { queued: 'empty', running: 'warn', done: 'ok', stopped: 'warn', failed: 'fail' };
const JOB_ICON: Record<string, string> = { queued: '…', running: '▶', done: '✓', stopped: '■', failed: '✕' };

export function JobBadge({ status }: { status: string }) {
  return (
    <span className={`badge health ${HEALTH_BADGE[JOB_HEALTH[status] ?? ''] ?? ''}`}>
      <span aria-hidden="true">{JOB_ICON[status] ?? '•'}</span> {JOB_STATUS_LABEL[status] ?? status}
    </span>
  );
}

/** A horizontal meter with its value written beside it. */
export function Meter({ value, max = 100, label, text }: { value: number | null; max?: number; label: string; text?: string }) {
  const share = value == null || !max ? 0 : Math.max(0, Math.min(1, value / max));
  const shown = text ?? (value == null ? '—' : max === 100 ? pct(value) : `${num(value)} از ${num(max)}`);
  return (
    <span className="meter-wrap">
      <span className="meter" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={value ?? undefined} aria-valuetext={shown}>
        <span className="meter-fill" style={{ width: `${share * 100}%` }} />
      </span>
      <span className="small tnum">{shown}</span>
    </span>
  );
}

/** A row of big numbers with a word under each (import previews). */
export function StatChips({ items }: { items: { label: string; value: number; cls?: string }[] }) {
  return (
    <div className="stat-chips">
      {items.map((i) => (
        <div key={i.label} className={`stat ${i.cls ?? ''}`}>
          <span className="stat-value num">{num(i.value)}</span>
          <span className="stat-label">{i.label}</span>
        </div>
      ))}
    </div>
  );
}
