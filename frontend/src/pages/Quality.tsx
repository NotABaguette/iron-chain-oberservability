// «کیفیت داده»: health per source, completeness by product / company with the missing months,
// Codal backfill progress and the latest audit with its checks (GET /api/quality).
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getQuality, isMissingRoute } from '../api/client';
import type { AuditCheck, CodalBackfillRow, CompletenessRow, Quality as QualityData, QualityIssue, QualitySource } from '../api/types';
import { HealthBadge, Meter } from '../components/Health';
import { Page } from '../components/Layout';
import { ServerUpdateNote } from '../components/Provenance';
import { Empty, ErrorState, Loading } from '../components/States';
import { ago, DASH, faDigits, faText, HEALTH_ICON, isoJ, jDate, num } from '../fa';
import { jDaysBetween } from '../lib/ym';

const ISSUE_LABEL: Record<string, string> = {
  stale: 'کهنگی',
  gap: 'کمبود داده',
  outlier: 'ناهنجاری',
  parser_drift: 'تغییر در خواندن',
  refetch_diff: 'تفاوت با منبع',
  rate_mismatch: 'ناهمخوانی نرخ',
  identity: 'هویت شرکت',
  unmapped: 'نگاشت‌نشده',
  thin: 'کم‌معامله',
  cooldown: 'وقفهٔ کدال',
  format: 'قالب پاسخ',
  run_failed: 'اجرای ناموفق',
};

const CHECK_LABEL: Record<string, string> = {
  reparse: 'بازخوانی پاسخ‌های ذخیره‌شده',
  refetch: 'مقایسه با منبع',
  outliers: 'قیمت‌های پرت',
  unmapped: 'نام‌های نگاشت‌نشده',
  thin: 'ماه‌های کم‌معامله',
  rate: 'نرخ چاپ‌شده در گزارش',
  identity: 'هویت شرکت‌ها',
  amendments: 'اصلاحیه‌ها',
  letters: 'نامه‌ها',
  fx_refetch: 'مقایسهٔ دلار با TGJU',
  fx_columns: 'ستون‌های صفحهٔ TGJU',
  fx_gap: 'فاصلهٔ دلار آزاد و نیما',
};

const IDENTITY: Record<string, { status: string; label: string }> = {
  confirmed: { status: 'ok', label: 'تأییدشده' },
  mismatch: { status: 'fail', label: 'ناهمخوان' },
  unknown: { status: 'empty', label: 'نامعلوم' },
};

const COMPLETENESS_GROUPS = [
  { source: 'ime', title: 'بورس کالا — هر محصول', unit: 'ماه' },
  { source: 'codal', title: 'کدال — هر شرکت', unit: 'ماه' },
  { source: 'fx', title: 'دلار — روزهای معاملاتی', unit: 'روز' },
];

export default function Quality() {
  const q = useQuery({ queryKey: ['quality'], queryFn: getQuality, refetchInterval: 5 * 60_000 });
  return (
    <Page title="کیفیت داده" sub="هر منبع چقدر تازه و کامل است و آخرین بازبینی چه یافت">
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        isMissingRoute(q.error) ? (
          <div className="panel">
            <ServerUpdateNote what="صفحهٔ کیفیت داده" />
          </div>
        ) : (
          <ErrorState error={q.error} retry={() => q.refetch()} />
        )
      ) : (
        <QualityBody d={q.data} />
      )}
    </Page>
  );
}

function QualityBody({ d }: { d: QualityData }) {
  const counts = { ok: 0, warn: 0, fail: 0, empty: 0 } as Record<string, number>;
  for (const s of d.sources) counts[s.status] = (counts[s.status] ?? 0) + 1;
  return (
    <>
      <div className="panel quality-head">
        <div>
          <div className="small muted">وضعیت کلی</div>
          <div className="big-status">
            <HealthBadge status={d.overall} />
          </div>
        </div>
        <div className="quality-counts" aria-label="شمار منابع بر پایهٔ وضعیت">
          {(['ok', 'warn', 'fail', 'empty'] as const).map((s) =>
            counts[s] ? (
              <span key={s} className="small">
                <span aria-hidden="true">{HEALTH_ICON[s]}</span> {num(counts[s])} منبع {s === 'ok' ? 'سالم' : s === 'warn' ? 'با هشدار' : s === 'fail' ? 'با خطا' : 'بدون داده'}
              </span>
            ) : null,
          )}
        </div>
        <span className="spacer" />
        <div className="small muted">
          ساخته‌شده {isoJ(d.generated_at)}
          {d.today && <> · امروز {jDate(d.today)}</>}
        </div>
      </div>

      <section aria-labelledby="q-sources">
        <h2 id="q-sources" className="section-title">سلامت منابع</h2>
        <div className="src-grid">
          {d.sources.map((s) => (
            <SourceCard key={s.source} s={s} today={d.today} now={d.generated_at} />
          ))}
        </div>
      </section>

      <section aria-labelledby="q-complete" className="panel">
        <div className="panel-head">
          <h2 id="q-complete">کامل بودن داده</h2>
          <span className="unit">از نخستین ماه دارای داده تا آخرین ماه تمام‌شده · ماه‌های بی‌داده، تازه‌ترین اول</span>
        </div>
        {COMPLETENESS_GROUPS.map((g) => (
          <CompletenessTable key={g.source} title={g.title} unit={g.unit} rows={d.completeness.filter((r) => r.source === g.source)} />
        ))}
        {d.completeness.length === 0 && <Empty title="هنوز داده‌ای برای سنجش کامل بودن نیست" />}
      </section>

      {d.codal_backfill.length > 0 && <Backfill rows={d.codal_backfill} />}

      <AuditPanel audit={d.audit} />
    </>
  );
}

function SourceCard({ s, today, now }: { s: QualitySource; today?: string; now: string }) {
  const age = s.last_date && today ? jDaysBetween(s.last_date, today) : null;
  return (
    <article className={`src-card st-${s.status}`} aria-labelledby={`src-${s.source}`}>
      <div className="src-card-head">
        <h3 id={`src-${s.source}`}>{s.name_fa}</h3>
        <HealthBadge status={s.status} />
      </div>
      <dl className="kv">
        <dt>آخرین داده</dt>
        <dd>
          {s.last_date ? jDate(s.last_date) : 'بدون داده'}
          {age != null && age >= 0 && <span className="muted small"> · {age === 0 ? 'امروز' : `${num(age)} روز پیش`}</span>}
          {s.threshold_days != null && <span className="muted small"> (آستانه {num(s.threshold_days)} روز)</span>}
        </dd>
        <dt>آخرین اجرا</dt>
        <dd>
          {s.last_run ? (
            <>
              {isoJ(s.last_run.at)} <span className="muted small">· {ago(s.last_run.at, now)}</span>
              <div className="small">
                <HealthBadge status={s.last_run.status === 'ok' || s.last_run.status === 'empty' ? 'ok' : 'fail'} label={s.last_run.status === 'ok' ? 'موفق' : s.last_run.status === 'empty' ? 'موفق، بی‌داده' : s.last_run.status} />{' '}
                <span className="muted">{num(s.last_run.rows)} ردیف</span>
              </div>
            </>
          ) : (
            <span className="muted">{s.source === 'bazaar' || s.source === 'global' || s.source === 'national' ? 'ورود دستی یا فایل' : 'هنوز اجرا نشده'}</span>
          )}
        </dd>
      </dl>
      <p className="src-summary">{faText(s.summary_fa)}</p>
      {s.issues.length > 0 && <Issues issues={s.issues} />}
    </article>
  );
}

function Issues({ issues }: { issues: QualityIssue[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? issues : issues.slice(0, 3);
  return (
    <>
      <ul className="issues">
        {shown.map((i, k) => (
          <li key={k} className={`issue lv-${i.level}`}>
            <span className="issue-icon" aria-hidden="true">
              {HEALTH_ICON[i.level] ?? '•'}
            </span>
            <span>
              <span className="sr-only">{i.level === 'fail' ? 'خطا: ' : 'هشدار: '}</span>
              <span className="issue-code">{ISSUE_LABEL[i.code] ?? i.code}</span> {faText(i.message_fa)}
            </span>
          </li>
        ))}
      </ul>
      {issues.length > 3 && (
        <button type="button" className="btn small" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? 'نمایش کمتر' : `${num(issues.length - 3)} مورد دیگر`}
        </button>
      )}
    </>
  );
}

function MissingChips({ months, total, unit }: { months: string[]; total: number; unit: string }) {
  const [open, setOpen] = useState(false);
  if (total === 0) return <span className="small up">✓ کامل</span>;
  const shown = open ? months : months.slice(0, 6);
  const hidden = months.length - shown.length;
  const older = Math.max(0, total - months.length);
  return (
    <span className="month-chips">
      {shown.map((m) => (
        <span key={m} className="mchip ltr">
          {faDigits(m)}
        </span>
      ))}
      {hidden > 0 ? (
        <button type="button" className="linkish small" aria-expanded={false} onClick={() => setOpen(true)}>
          و {num(hidden + older)} {unit} دیگر
        </button>
      ) : (
        older > 0 && <span className="small muted">و {num(older)} {unit} قدیمی‌تر</span>
      )}
    </span>
  );
}

function CompletenessTable({ title, unit, rows }: { title: string; unit: string; rows: CompletenessRow[] }) {
  if (rows.length === 0) return null;
  return (
    <div className="complete-group">
      <h3>{title}</h3>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={`کامل بودن داده: ${title}`}>
        <table className="data">
          <thead>
            <tr>
              <th scope="col">نام</th>
              <th scope="col">بازه</th>
              <th scope="col">
                {unit === 'روز' ? 'روزهای دارای نرخ' : 'ماه‌های دارای داده'}
              </th>
              <th scope="col">کامل بودن</th>
              <th scope="col">{unit === 'روز' ? 'ماه‌های کم‌داده' : 'ماه‌های بی‌داده'}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <td>
                  {r.name_fa}
                  {r.active === false && <div className="small muted">بی‌معامله در ۱۲ ماه اخیر؛ تا آخرین ماه دارای داده سنجیده شد</div>}
                </td>
                <td className="small">
                  {jDate(r.first)} تا {jDate(r.last)}
                </td>
                <td className="tnum">
                  {num(r.present)} از {num(r.expected)}
                </td>
                <td>
                  <Meter value={r.pct} label={`کامل بودن ${r.name_fa}`} />
                </td>
                <td style={{ whiteSpace: 'normal', minWidth: 220 }}>
                  <MissingChips months={r.missing} total={r.missing_count ?? r.missing.length} unit="ماه" />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Backfill({ rows }: { rows: CodalBackfillRow[] }) {
  return (
    <section className="panel" aria-labelledby="q-backfill">
      <div className="panel-head">
        <h2 id="q-backfill">پیشرفت دریافت گزارش‌های کدال</h2>
        <span className="unit">ماه‌های خوانده‌شده از گزارش‌های ماهانه، از نخستین گزارش داده‌دار</span>
      </div>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="پیشرفت کدال">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">نماد</th>
              <th scope="col">شرکت</th>
              <th scope="col">ماه‌های خوانده‌شده</th>
              <th scope="col" className="n">در صف دریافت</th>
              <th scope="col" className="n">خطای خواندن</th>
              <th scope="col" className="n">نیاز به بازبینی</th>
              <th scope="col">نام در کدال</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const id = IDENTITY[r.identity] ?? { status: 'empty', label: r.identity };
              return (
                <tr key={r.ticker}>
                  <td>{r.ticker}</td>
                  <td>{r.name_fa}</td>
                  <td>
                    <Meter value={r.resolved} max={r.expected || 1} label={`ماه‌های خوانده‌شدهٔ ${r.name_fa}`} text={`${num(r.resolved)} از ${num(r.expected)}`} />
                    {r.first && <div className="small muted">از {jDate(r.first)}</div>}
                  </td>
                  <td className="n">{num(r.queued)}</td>
                  <td className="n">{r.failed ? <span className="down">{num(r.failed)}</span> : num(0)}</td>
                  <td className="n">{num(r.needs_review)}</td>
                  <td>
                    <HealthBadge status={id.status} label={id.label} />
                    {r.codal_name && r.identity !== 'confirmed' && <div className="small muted">«{r.codal_name}»</div>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function AuditPanel({ audit }: { audit: QualityData['audit'] }) {
  return (
    <section className="panel" aria-labelledby="q-audit">
      <div className="panel-head">
        <h2 id="q-audit">آخرین بازبینی داده</h2>
        {audit && (
          <span className="unit">
            {isoJ(audit.run_at)} · {audit.refetch > 0 ? `مقایسه با منبع: ${num(audit.refetch)} بازه` : 'بدون مقایسه با منبع (فقط داده‌های ذخیره‌شده)'}
          </span>
        )}
      </div>
      {!audit ? (
        <Empty title="بازبینی هنوز اجرا نشده است" hint={<>روی سرور اجرا کنید: <span className="ltr">python -m orechain audit</span></>} />
      ) : (
        <AuditChecks checks={audit.checks} />
      )}
    </section>
  );
}

function AuditChecks({ checks }: { checks: AuditCheck[] }) {
  return (
    <ul className="checks">
      {checks.map((c, i) => (
        <li key={i} className={`check st-${c.status}`}>
          <div className="check-head">
            <HealthBadge status={c.status} />
            <b>{CHECK_LABEL[c.check] ?? c.check}</b>
            <span className="small muted">{c.source === 'ime' ? 'بورس کالا' : c.source === 'codal' ? 'کدال' : c.source === 'fx' ? 'دلار' : c.source}</span>
          </div>
          <p className="check-msg">{faText(c.message_fa)}</p>
          {(Object.keys(c.counts ?? {}).length > 0 || (c.samples ?? []).length > 0) && (
            <details>
              <summary className="small">جزئیات{(c.samples ?? []).length > 0 ? ` و ${num(c.samples.length)} نمونه` : ''}</summary>
              {Object.keys(c.counts ?? {}).length > 0 && (
                <dl className="counts">
                  {Object.entries(c.counts).map(([k, v]) => (
                    <div key={k}>
                      <dt className="ltr">{k}</dt>
                      <dd className="num">{typeof v === 'number' ? num(v, 2) : String(v ?? DASH)}</dd>
                    </div>
                  ))}
                </dl>
              )}
              {(c.samples ?? []).length > 0 && <Samples rows={c.samples} />}
            </details>
          )}
        </li>
      ))}
    </ul>
  );
}

function Samples({ rows }: { rows: Record<string, unknown>[] }) {
  const cols = [...new Set(rows.flatMap((r) => Object.keys(r)))].slice(0, 8);
  const cell = (v: unknown) => (v == null ? DASH : typeof v === 'number' ? num(v, 2) : typeof v === 'object' ? JSON.stringify(v) : String(v));
  return (
    <div className="table-wrap" tabIndex={0} role="region" aria-label="نمونه‌ها">
      <table className="data">
        <thead>
          <tr>
            {cols.map((c) => (
              <th key={c} scope="col" className="ltr">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {cols.map((c) => (
                <td key={c} className={typeof r[c] === 'number' ? 'n' : undefined}>
                  <span className="wrap-cell narrow">{cell(r[c])}</span>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
