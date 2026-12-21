// «داده‌ها و منابع»: what each source holds, its automatic collection switch, and three actions:
// back up and wipe, fetch again from the source, fill from own files (dry run first).
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { ApiError, dataAdmin, isMissingRoute } from '../../api/client';
import type { DataImportRecord, DataImportResult, DataJob, DataSourceRow } from '../../api/types';
import { SelectField } from '../../components/Controls';
import { Dialog } from '../../components/Dialog';
import { HealthBadge, JobBadge, Meter, StatChips } from '../../components/Health';
import { ServerUpdateNote } from '../../components/Provenance';
import { Empty, errorText, Loading } from '../../components/States';
import { ago, bytes, DASH, faDigits, faText, isoJ, jDate, MONTHS_FA, num } from '../../fa';
import { fmtYm } from '../../lib/ym';
import { imeLead, ImePreview, isImeReport } from './ImeImport';

const RECOLLECTABLE = ['ime', 'codal', 'fx', 'global'];
const IMPORTABLE = ['ime', 'fx', 'codal'];
const TEMPLATE = ['fx', 'codal'];
/** Earliest year offered as a re-collect start, per source. */
const FIRST_YEAR: Record<string, number> = { ime: 1387, codal: 1397, fx: 1390, global: 1400 };

/** What a reset deletes, per source (from the contract). */
const WIPES: Record<string, string[]> = {
  ime: ['ime_trade', 'data_import', 'raw_document'],
  codal: ['codal_letter', 'codal_fact', 'company_month', 'company_energy_month', 'company_input_month', 'codal_state', 'data_import', 'raw_document'],
  fx: ['fx_rate', 'data_import', 'raw_document'],
  global: ['mkt_obs', 'mkt_import', 'raw_document'],
  manual: ['price_obs', 'national_stat'],
};
const TABLE_FA: Record<string, string> = {
  ime_trade: 'معاملات بورس کالا',
  raw_document: 'فایل‌های خام دریافتی',
  data_import: 'سابقهٔ فایل‌های خودتان',
  codal_letter: 'نامه‌های کدال',
  codal_fact: 'ردیف‌های گزارش‌های کدال',
  company_month: 'فروش و تولید ماهانهٔ شرکت‌ها',
  company_energy_month: 'انرژی ماهانهٔ شرکت‌ها',
  company_input_month: 'مواد اولیهٔ ماهانهٔ شرکت‌ها',
  codal_state: 'وضعیت دریافت کدال',
  fx_rate: 'نرخ‌های دلار',
  mkt_obs: 'مقادیر قیمت‌های جهانی',
  mkt_import: 'سابقهٔ فایل‌های جهانی واردشده',
  price_obs: 'قیمت‌های واردشده به دست کاربران',
  national_stat: 'آمار ملی تولید و مصرف',
};
const KEPT = 'کاربران، توکن‌ها، گزارش رویدادها، محصولات، شرکت‌ها، قواعد نگاشت، حلقه‌های زنجیره، تعرفه‌های انرژی، نسبت‌های رسمی، فهرست سری‌های جهانی و تنظیمات';
const UNIT_FA: Record<string, string> = { window: 'بازه', day: 'روز', report: 'گزارش', month: 'ماه', letter: 'نامه', file: 'فایل', series: 'سری', source: 'منبع' };
const RUN_STATUS: Record<string, [string, string]> = {
  ok: ['ok', 'موفق'],
  failed: ['fail', 'ناموفق'],
  fail: ['fail', 'ناموفق'],
  running: ['warn', 'در حال اجرا'],
  skipped: ['skipped', 'رد شد'],
  stopped: ['warn', 'متوقف شد'],
};
const active = (j: DataJob | null | undefined) => !!j && (j.status === 'queued' || j.status === 'running');

type Action = { kind: 'reset' | 'recollect' | 'import'; source: string; name: string } | null;

export function DataSources() {
  const qc = useQueryClient();
  const jobs = useQuery({
    queryKey: ['admin', 'data', 'jobs'],
    queryFn: dataAdmin.jobs,
    refetchInterval: (q) => (q.state.data?.some(active) ? 5000 : false),
    retry: (n, e) => !isMissingRoute(e) && n < 2,
  });
  const anyRunning = !!jobs.data?.some(active);
  const sources = useQuery({
    queryKey: ['admin', 'data', 'sources'],
    queryFn: dataAdmin.sources,
    refetchInterval: anyRunning ? 5000 : false,
    retry: (n, e) => !isMissingRoute(e) && n < 2,
  });
  // A job that just finished changed the source's counts: reload them once.
  const wasRunning = useRef(false);
  useEffect(() => {
    if (wasRunning.current && !anyRunning) void qc.invalidateQueries({ queryKey: ['admin', 'data', 'sources'] });
    wasRunning.current = anyRunning;
  }, [anyRunning, qc]);
  const [action, setAction] = useState<Action>(null);
  const close = () => setAction(null);

  if (isMissingRoute(sources.error))
    return (
      <div className="panel">
        <ServerUpdateNote what="بخش «داده‌ها و منابع»" />
      </div>
    );
  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <h2>داده‌ها و منابع</h2>
          <span className="unit">هر منبع: چه دارد، از کجا آمده و چه می‌توان با آن کرد</span>
        </div>
        <ul className="howto">
          <li>
            <b>پشتیبان و پاک کردن:</b> نخست از کل پایگاه داده پشتیبان گرفته می‌شود، سپس داده‌های همان منبع پاک می‌شوند. با بازگرداندن پشتیبان برمی‌گردند.
          </li>
          <li>
            <b>دریافت دوباره از منبع:</b> از سایت رسمی همان منبع، از ماهی که انتخاب می‌کنید، با همان قواعد همیشگی دوباره دریافت می‌شود.
          </li>
          <li>
            <b>بارگذاری فایل:</b> منبع را فقط از فایل‌های خودتان پر کنید؛ همیشه نخست پیش‌نمایش، سپس «اعمال».
          </li>
        </ul>
      </div>
      {sources.isPending ? (
        <Loading />
      ) : sources.isError ? (
        <div className="panel">
          <p className="form-error" role="alert">
            {faText(errorText(sources.error))}
          </p>
        </div>
      ) : sources.data.length === 0 ? (
        <Empty title="منبعی گزارش نشد" />
      ) : (
        <section className="src-grid admin" aria-label="منابع داده">
          {sources.data.map((s) => (
            <SourceCard key={s.source} s={s} job={jobs.data?.find((j) => j.source === s.source && active(j)) ?? s.job} onAction={(kind) => setAction({ kind, source: s.source, name: s.name_fa })} />
          ))}
        </section>
      )}
      <JobsPanel q={jobs} />
      <ImportsPanel />
      <div className="panel danger-zone">
        <div className="panel-head">
          <h2>همهٔ منابع با هم</h2>
          <span className="unit">برای شروع کامل از صفر</span>
          <span className="spacer" />
          <button className="btn danger" type="button" onClick={() => setAction({ kind: 'reset', source: 'all', name: 'همهٔ منابع' })}>
            پشتیبان و پاک کردن همه
          </button>
        </div>
      </div>
      {action?.kind === 'reset' && <ResetDialog source={action.source} name={action.name} onClose={close} />}
      {action?.kind === 'recollect' && <RecollectDialog source={action.source} name={action.name} onClose={close} />}
      {action?.kind === 'import' && <ImportDialog source={action.source} name={action.name} onClose={close} />}
    </>
  );
}

function RunLine({ run }: { run: DataSourceRow['last_run'] }) {
  if (!run) return <>هنوز اجرا نشده</>;
  const [st, label] = RUN_STATUS[run.status] ?? ['', run.status];
  return (
    <>
      <HealthBadge status={st} label={label} /> {isoJ(run.finished_at)}
      {run.finished_at && <span className="muted nowrap"> ({ago(run.finished_at)})</span>}
      {run.message && (
        <div className="small muted wrap-any" dir="auto">
          {faText(run.message)}
        </div>
      )}
    </>
  );
}

function SourceCard({ s, job, onAction }: { s: DataSourceRow; job: DataJob | null; onAction: (k: 'reset' | 'recollect' | 'import') => void }) {
  const running = active(job);
  return (
    <article className={`src-card admin-card${running ? ' st-warn' : s.rows ? ' st-ok' : ' st-empty'}`} aria-labelledby={`src-${s.source}`}>
      <header className="src-card-head">
        <h3 id={`src-${s.source}`}>{s.name_fa}</h3>
        <span className="ltr small muted">{s.source}</span>
        <span className="spacer" />
        {s.rows ? <HealthBadge status="ok" label="دارای داده" /> : <HealthBadge status="empty" />}
      </header>
      <dl className="kv">
        <dt>ردیف‌ها</dt>
        <dd className="tnum">{num(s.rows)}</dd>
        <dt>بازهٔ داده</dt>
        <dd>{s.first || s.last ? `${jDate(s.first)} تا ${jDate(s.last)}` : DASH}</dd>
        <dt>فایل‌های خام</dt>
        <dd>
          {num(s.raw_files)} فایل · {bytes(s.raw_bytes)}
        </dd>
        {s.imports != null && (
          <>
            <dt>فایل‌های خودتان</dt>
            <dd>{s.imports ? `${num(s.imports)} فایل واردشده` : 'هنوز فایلی وارد نشده'}</dd>
          </>
        )}
        <dt>آخرین اجرا</dt>
        <dd>
          <RunLine run={s.last_run} />
        </dd>
      </dl>
      <AutoSwitch s={s} />
      {job && running && <JobProgress job={job} />}
      <div className="card-actions">
        <button className="btn danger small" type="button" disabled={running} title={running ? 'تا پایان دریافت در جریان ممکن نیست' : undefined} onClick={() => onAction('reset')}>
          پشتیبان و پاک کردن
        </button>
        {RECOLLECTABLE.includes(s.source) && (
          <button className="btn small" type="button" disabled={running} title={running ? 'یک دریافت در جریان است' : undefined} onClick={() => onAction('recollect')}>
            دریافت دوباره از منبع
          </button>
        )}
        {IMPORTABLE.includes(s.source) && (
          <button className="btn small" type="button" onClick={() => onAction('import')}>
            بارگذاری فایل
          </button>
        )}
        {s.source === 'global' && (
          <Link className="btn small" to="/global/import">
            بارگذاری فایل
          </Link>
        )}
        {s.source === 'manual' && (
          <>
            <Link className="btn small" to="/admin/prices">
              قیمت‌های دستی
            </Link>
            <Link className="btn small" to="/admin/national">
              آمار ملی
            </Link>
          </>
        )}
      </div>
    </article>
  );
}

function AutoSwitch({ s }: { s: DataSourceRow }) {
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: (auto: boolean) => dataAdmin.setAuto(s.source, auto),
    onSuccess: (row) => {
      qc.setQueryData<DataSourceRow[]>(['admin', 'data', 'sources'], (old) => old?.map((x) => (x.source === row.source ? row : x)));
    },
  });
  const manual = s.source === 'manual';
  const on = m.isPending ? !!m.variables : s.auto;
  return (
    <div className="switch-row">
      <label className="switch">
        <input type="checkbox" role="switch" checked={on} aria-checked={on} disabled={manual || m.isPending} onChange={(e) => m.mutate(e.target.checked)} />
        <span className="switch-track" aria-hidden="true">
          <span className="switch-knob" />
        </span>
        <span>
          دریافت خودکار: <b>{on ? 'روشن' : 'خاموش'}</b>
        </span>
      </label>
      {manual && <span className="small muted">ورود دستی همیشه با کاربران است.</span>}
      {m.isError && (
        <span className="form-error small" role="alert">
          {isMissingRoute(m.error) ? 'این سرور نیاز به به‌روزرسانی دارد.' : faText(errorText(m.error))}
        </span>
      )}
    </div>
  );
}

function JobProgress({ job }: { job: DataJob }) {
  const qc = useQueryClient();
  const cancel = useMutation({
    mutationFn: () => dataAdmin.cancelJob(job.id),
    onSettled: () => qc.invalidateQueries({ queryKey: ['admin', 'data'] }),
  });
  const p = job.progress;
  const unit = p ? (UNIT_FA[p.unit] ?? p.unit) : '';
  return (
    <div className="job-box" role="group" aria-label={`دریافت دوباره ${job.source}`}>
      <div className="job-line">
        <JobBadge status={job.status} />
        <span className="small">{job.from ? `از ${jDate(job.from)}` : 'کل تاریخچهٔ منبع'}</span>
        <span className="spacer" />
        <button className="btn small" type="button" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
          توقف
        </button>
      </div>
      {p && !(job.status === 'queued' && !p.done) && (
        <Meter
          value={p.total ? p.done : null}
          max={p.total || 1}
          label={`پیشرفت دریافت ${job.source}`}
          text={p.total ? `${num(p.done)} از ${num(p.total)} ${unit}` : `${num(p.done)} ${unit}`}
        />
      )}
      <div className="small muted">
        {job.started_at ? (
          <>
            {num(job.rows ?? 0)} ردیف تا اینجا · آغاز {isoJ(job.started_at)}
          </>
        ) : (
          <>
            هنوز آغاز نشده · درخواست {isoJ(job.requested_at)}
            {job.requested_by && (
              <>
                {' '}
                به‌دست <bdi>{job.requested_by}</bdi>
              </>
            )}
          </>
        )}
      </div>
      {job.next_try_at && (
        <div className="small">
          <span aria-hidden="true">⏳ </span>دور بعد: {isoJ(job.next_try_at)} ({ago(job.next_try_at)})
        </div>
      )}
      {job.message && (
        <div className="small wrap-any" dir="auto">
          {faText(job.message)}
        </div>
      )}
      {cancel.isError && (
        <span className="form-error small" role="alert">
          {faText(errorText(cancel.error))}
        </span>
      )}
    </div>
  );
}

function JobsPanel({ q }: { q: UseQueryResult<DataJob[]> }) {
  if (q.isPending || isMissingRoute(q.error)) return null;
  if (q.isError)
    return (
      <div className="panel">
        <p className="form-error">{faText(errorText(q.error))}</p>
      </div>
    );
  const rows = q.data;
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>کارهای دریافت دوباره</h2>
        <span className="unit">{rows.some(active) ? 'هر ۵ ثانیه به‌روز می‌شود' : 'بیست کار آخر'}</span>
      </div>
      {rows.length === 0 ? (
        <Empty title="هنوز دریافت دوباره‌ای درخواست نشده است" />
      ) : (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="کارهای دریافت دوباره">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">منبع</th>
                <th scope="col">از ماه</th>
                <th scope="col">وضعیت</th>
                <th scope="col">پیشرفت</th>
                <th scope="col" className="n">ردیف</th>
                <th scope="col">درخواست</th>
                <th scope="col">آغاز</th>
                <th scope="col">پایان</th>
                <th scope="col">پیام</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((j) => (
                <tr key={j.id}>
                  <td className="ltr">{j.source}</td>
                  <td>{j.from ? jDate(j.from) : 'کل تاریخچه'}</td>
                  <td>
                    <JobBadge status={j.status} />
                  </td>
                  <td className="tnum small">{j.progress ? `${num(j.progress.done)}${j.progress.total ? ` از ${num(j.progress.total)}` : ''} ${UNIT_FA[j.progress.unit] ?? j.progress.unit}` : DASH}</td>
                  <td className="n">{num(j.rows ?? 0)}</td>
                  <td className="small">
                    {isoJ(j.requested_at)}
                    {j.requested_by && (
                      <span className="muted">
                        {' '}
                        · <bdi>{j.requested_by}</bdi>
                      </span>
                    )}
                  </td>
                  <td className="small">{isoJ(j.started_at)}</td>
                  <td className="small">{isoJ(j.finished_at)}</td>
                  <td className="small">
                    <span className="wrap-cell" dir="auto">
                      {faText(j.message) || DASH}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const LAYOUT_FA: Record<string, string> = { ime_trade_report: 'گزارش معاملات بورس کالا', fx_template: 'قالب دلار', codal_template: 'قالب کدال' };

function ImportsPanel() {
  const q = useQuery({ queryKey: ['admin', 'data', 'imports'], queryFn: () => dataAdmin.imports(), retry: (n, e) => !isMissingRoute(e) && n < 2 });
  if (q.isPending || isMissingRoute(q.error)) return null;
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>فایل‌های واردشده</h2>
        <span className="unit">پنجاه فایل آخر · هر فایل یک بار پذیرفته می‌شود (بر پایهٔ SHA-256)</span>
      </div>
      {q.isError ? (
        <p className="form-error">{faText(errorText(q.error))}</p>
      ) : q.data.length === 0 ? (
        <Empty title="هنوز فایلی وارد نشده است" />
      ) : (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="فایل‌های واردشده">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">منبع</th>
                <th scope="col">فایل</th>
                <th scope="col">نوع</th>
                <th scope="col">واردکننده</th>
                <th scope="col">زمان</th>
                <th scope="col" className="n">ردیف</th>
                <th scope="col" className="n">جدید</th>
                <th scope="col" className="n">به‌روزشده</th>
                <th scope="col" className="n">بدون تغییر</th>
                <th scope="col" className="n">نادیده</th>
              </tr>
            </thead>
            <tbody>
              {q.data.map((r: DataImportRecord) => (
                <tr key={r.id}>
                  <td className="ltr">{r.source}</td>
                  <td>
                    <span className="ltr wrap-any" title={r.sha256}>
                      {r.file_name}
                    </span>
                  </td>
                  <td>{r.layout ? (LAYOUT_FA[r.layout] ?? <span className="ltr">{r.layout}</span>) : DASH}</td>
                  <td className="ltr">{r.imported_by ?? DASH}</td>
                  <td className="small">{isoJ(r.imported_at)}</td>
                  <td className="n">{num(r.rows)}</td>
                  <td className="n">{num(r.inserted)}</td>
                  <td className="n">{num(r.updated)}</td>
                  <td className="n">{num(r.unchanged)}</td>
                  <td className="n">{num(r.skipped)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function ActionError({ e, what }: { e: unknown; what: string }) {
  if (isMissingRoute(e)) return <ServerUpdateNote what={what} />;
  let text = faText(errorText(e));
  if (e instanceof ApiError && e.status === 500) text = `پشتیبان‌گیری یا کار سرور ناموفق بود و چیزی پاک نشد: ${faText(e.message)}`;
  return (
    <p className="form-error wrap-any" role="alert">
      {text}
    </p>
  );
}

// ------------------------------------------------------------------ backup + reset
function ResetDialog({ source, name, onClose }: { source: string; name: string; onClose: () => void }) {
  const qc = useQueryClient();
  const [typed, setTyped] = useState('');
  const m = useMutation({ mutationFn: () => dataAdmin.reset(source, typed.trim()), onSuccess: () => qc.invalidateQueries() });
  const tables = source === 'all' ? [...new Set(Object.values(WIPES).flat())] : (WIPES[source] ?? []);
  const ok = typed.trim() === source;
  const r = m.data;
  return (
    <Dialog
      open
      title={`پشتیبان و پاک کردن: ${name}`}
      onClose={onClose}
      footer={
        r ? (
          <button className="btn primary" type="button" onClick={onClose} autoFocus>
            بستن
          </button>
        ) : (
          <>
            <button className="btn danger" type="submit" form="reset-form" disabled={!ok || m.isPending}>
              {m.isPending ? 'در حال پشتیبان‌گیری و پاک کردن…' : 'پشتیبان بگیر و پاک کن'}
            </button>
            <button className="btn" type="button" onClick={onClose}>
              انصراف
            </button>
          </>
        )
      }
    >
      {r ? (
        <div role="status">
          <p className="form-ok">
            <span aria-hidden="true">✓ </span>انجام شد. پشتیبان کامل پیش از پاک کردن گرفته شد.
          </p>
          <dl className="kv">
            <dt>پوشهٔ پشتیبان</dt>
            <dd className="ltr wrap-any">
              <code className="path">{r.backup}</code>
            </dd>
          </dl>
          <h3 className="sub-title">ردیف‌های پاک‌شده</h3>
          <table className="data compact">
            <tbody>
              {Object.entries(r.deleted).map(([t, n]) => (
                <tr key={t}>
                  <td>
                    {TABLE_FA[t] ?? t} <span className="ltr small muted">{t}</span>
                  </td>
                  <td className="n">{num(n)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {r.raw_files_moved != null && <p className="small">{num(r.raw_files_moved)} فایل خام به همان پوشهٔ پشتیبان منتقل شد.</p>}
          <p className="note small">برای برگرداندن، همین پوشه را با روش README («Backup and restore») بازگردانید.</p>
        </div>
      ) : (
        <form
          id="reset-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (ok) m.mutate();
          }}
        >
          <ol className="steps">
            <li>
              نخست یک <b>پشتیبان کامل</b> از پایگاه داده (و وضعیت دریافت کدال) در پوشهٔ پشتیبان روی سرور (معمولاً <span className="ltr">backups/</span>) ساخته می‌شود. اگر پشتیبان‌گیری ناموفق باشد، <b>هیچ چیز پاک نمی‌شود</b>.
            </li>
            <li>
              سپس این داده‌ها پاک می‌شوند:
              <ul className="wipe-list">
                {tables.map((t) => (
                  <li key={t}>
                    {TABLE_FA[t] ?? t} <span className="ltr small muted">{t}</span>
                  </li>
                ))}
              </ul>
              فایل‌های خام به همان پوشهٔ پشتیبان منتقل می‌شوند، پس می‌شود کار را برگرداند.
            </li>
            <li>دست نمی‌خورند: {KEPT}.</li>
          </ol>
          <label className="field confirm-field">
            <span className="field-label">
              برای تأیید، نام منبع را بنویسید: <code className="ltr">{source}</code>
            </span>
            <input className="ltr" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} data-autofocus aria-invalid={typed !== '' && !ok} />
          </label>
          {m.isError && <ActionError e={m.error} what="پاک کردن منبع" />}
        </form>
      )}
    </Dialog>
  );
}

// ------------------------------------------------------------------ re-collect
function monthOptions(source: string): { value: string; label: string }[] {
  const out = [{ value: '', label: 'پیش‌فرض منبع (آغاز معمول تاریخچه)' }];
  const now = new Intl.DateTimeFormat('en-US-u-ca-persian-nu-latn', { year: 'numeric', month: 'numeric', timeZone: 'Asia/Tehran' }).formatToParts(new Date());
  const y = Number(now.find((p) => p.type === 'year')?.value ?? 1405);
  const mo = Number(now.find((p) => p.type === 'month')?.value ?? 1);
  for (let yy = y; yy >= (FIRST_YEAR[source] ?? 1400); yy--)
    for (let mm = yy === y ? mo : 12; mm >= 1; mm--) out.push({ value: fmtYm(yy, mm), label: `${MONTHS_FA[mm - 1]} ${faDigits(yy)}` });
  return out;
}

function RecollectDialog({ source, name, onClose }: { source: string; name: string; onClose: () => void }) {
  const qc = useQueryClient();
  const [from, setFrom] = useState('');
  const m = useMutation({
    mutationFn: () => dataAdmin.recollect(source, from || undefined),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin', 'data'] }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    m.mutate();
  };
  const job = m.data;
  return (
    <Dialog
      open
      title={`دریافت دوباره از منبع: ${name}`}
      onClose={onClose}
      footer={
        job ? (
          <button className="btn primary" type="button" onClick={onClose} autoFocus>
            بستن
          </button>
        ) : (
          <>
            <button className="btn primary" type="submit" form="recollect-form" disabled={m.isPending}>
              {m.isPending ? 'در حال ثبت…' : 'در صف بگذار'}
            </button>
            <button className="btn" type="button" onClick={onClose}>
              انصراف
            </button>
          </>
        )
      }
    >
      {job ? (
        <div role="status">
          <p className="form-ok">
            <span aria-hidden="true">✓ </span>در صف قرار گرفت. پیشرفت روی کارت منبع و در جدول کارها نشان داده می‌شود (هر ۵ ثانیه).
          </p>
          {job.next_try_at && <p className="small">دور بعد: {isoJ(job.next_try_at)}</p>}
          {job.message && <p className="small">{faText(job.message)}</p>}
        </div>
      ) : (
        <form id="recollect-form" className="stack-form" onSubmit={submit}>
          <SelectField label="از ماه" value={from} options={monthOptions(source)} onChange={setFrom} />
          <ul className="howto">
            <li>داده‌های فعلی پاک نمی‌شوند و ردیف تکراری دوباره ثبت نمی‌شود. برای شروع از صفر، نخست «پشتیبان و پاک کردن».</li>
            <li>
              درخواست در صف می‌رود و برنامهٔ زمان‌بندی سرور آن را با همان جمع‌آورها و قواعد همیشگی اجرا می‌کند: دست‌کم یک ثانیه فاصله میان درخواست‌ها، و توقف در برابر هر مانع
              منبع (بدون تلاش برای دور زدن آن).
            </li>
            {source === 'codal' && (
              <li className="warn-item">
                <span aria-hidden="true">⏳ </span>
                <b>تاریخچهٔ کامل کدال چند روز طول می‌کشد.</b> کدال پس از هر دور ۲۴ ساعت مکث می‌خواهد؛ کار خودش پس از مکث ادامه می‌یابد و زمان دور بعد روی کارت دیده می‌شود.
              </li>
            )}
          </ul>
          {m.isError && <ActionError e={m.error} what="دریافت دوباره" />}
        </form>
      )}
    </Dialog>
  );
}

// ------------------------------------------------------------------ own files
const IMPORT_HELP: Record<string, string> = {
  ime: 'گزارش معاملات را همان‌طور که از سایت ime.co.ir گرفته‌اید بارگذاری کنید (tableExport.csv، یا همان جدول به‌صورت xlsx). کالاهای بیرون از زنجیره (مس، سیمان، …) خودکار کنار گذاشته می‌شوند و روزی که پیش‌تر ذخیره شده فقط مقایسه می‌شود.',
  fx: 'ستون‌ها: date (تاریخ شمسی)، free (دلار آزاد) و nima (دلار نیما)، هر دو به ریال برای هر دلار.',
  codal: 'ستون‌ها: company (نماد)، month (ماه شمسی yyyy/mm)، product، market (domestic یا export)، tonnage، amount_rial و note. همان‌طور که وارد کرده‌اید ذخیره می‌شود و در «منبع» با نام شما و زمان دیده می‌شود.',
};

function cell(v: unknown): string {
  if (v == null || v === '') return '';
  if (typeof v === 'number') return num(v, Number.isInteger(v) ? 0 : 2);
  if (typeof v === 'boolean') return v ? 'بله' : 'خیر';
  if (typeof v === 'object') return JSON.stringify(v);
  return faDigits(String(v));
}

function ImportDialog({ source, name, onClose }: { source: string; name: string; onClose: () => void }) {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const preview = useMutation({ mutationFn: () => dataAdmin.importFile(source, file!, true) });
  const apply = useMutation({ mutationFn: () => dataAdmin.importFile(source, file!, false), onSuccess: () => qc.invalidateQueries() });
  const done = apply.data;
  const compareOnly = !!preview.data && isImeReport(preview.data) && preview.data.inserted === 0 && (preview.data.compare?.length ?? 0) > 0;
  return (
    <Dialog
      open
      wide
      title={`بارگذاری فایل: ${name}`}
      onClose={onClose}
      footer={
        done ? (
          <button className="btn primary" type="button" onClick={onClose} autoFocus>
            بستن
          </button>
        ) : (
          <>
            {preview.data && (
              <button className="btn primary" type="button" disabled={apply.isPending} onClick={() => apply.mutate()}>
                {apply.isPending ? 'در حال ذخیره…' : compareOnly ? 'ثبت فایل و نتیجهٔ مقایسه' : 'اعمال'}
              </button>
            )}
            <button className="btn" type="button" onClick={onClose}>
              انصراف
            </button>
          </>
        )
      }
    >
      {done ? (
        <div role="status">
          <p className="form-ok">
            <span aria-hidden="true">✓ </span>
            {isImeReport(done) ? (
              <>ذخیره شد: {imeLead(done, true)}.</>
            ) : (
              <>
                ذخیره شد: {num(done.inserted)} ردیف جدید، {num(done.updated)} به‌روزشده، {num(done.unchanged)} بدون تغییر، {num(done.skipped)} نادیده.
              </>
            )}
          </p>
          {(done.compare?.length ?? 0) > 0 && <p className="small">نتیجهٔ مقایسه با داده‌های ذخیره‌شده در گزارش رویدادها ثبت شد.</p>}
          <p className="small">فایل با اثر SHA-256 در بایگانی خام نگه داشته شد و هر ردیف به ردیف خود در فایل ارجاع دارد.</p>
        </div>
      ) : (
        <>
          <p className="note">{IMPORT_HELP[source]}</p>
          <form
            className="form-row"
            onSubmit={(e) => {
              e.preventDefault();
              if (file) preview.mutate();
            }}
          >
            <label className="field">
              <span className="field-label">فایل (.xlsx یا .csv، تا ۲۰ مگابایت)</span>
              <input
                type="file"
                accept=".xlsx,.csv"
                required
                data-autofocus
                onChange={(e) => {
                  setFile(e.target.files?.[0] ?? null);
                  preview.reset();
                  apply.reset();
                }}
              />
            </label>
            <button className="btn" type="submit" disabled={!file || preview.isPending}>
              {preview.isPending ? 'در حال بررسی…' : 'پیش‌نمایش (چیزی ذخیره نمی‌شود)'}
            </button>
            {TEMPLATE.includes(source) && (
              <a className="btn small" href={dataAdmin.templateUrl(source)} download>
                دریافت قالب Excel
              </a>
            )}
          </form>
          {preview.isError && <ActionError e={preview.error} what="بارگذاری فایل برای این منبع" />}
          {preview.data && (isImeReport(preview.data) ? <ImePreview r={preview.data} /> : <ImportPreview r={preview.data} />)}
          {apply.isError && <ActionError e={apply.error} what="بارگذاری فایل برای این منبع" />}
        </>
      )}
    </Dialog>
  );
}

function ImportPreview({ r }: { r: DataImportResult }) {
  const rows = r.preview.slice(0, 20);
  const cols = [...new Set(rows.flatMap((x) => Object.keys(x)))];
  const numeric = new Set(cols.filter((c) => rows.some((x) => typeof x[c] === 'number') && rows.every((x) => x[c] == null || typeof x[c] === 'number')));
  return (
    <div className="import-preview">
      <p className="small">
        <span className="ltr">{r.file.name}</span> · {num(r.file.rows)} ردیف · <span className="ltr" title={r.file.sha256}>SHA-256 {r.file.sha256.slice(0, 12)}…</span>
        {r.detected?.layout && (
          <>
            {' '}
            · قالب شناخته‌شده: <span className="ltr">{r.detected.layout}</span>
          </>
        )}
      </p>
      <StatChips
        items={[
          { label: 'جدید', value: r.inserted, cls: 'good' },
          { label: 'به‌روزشده', value: r.updated, cls: r.updated ? 'warn' : '' },
          { label: 'بدون تغییر', value: r.unchanged },
          { label: 'نادیده', value: r.skipped },
          { label: 'خطا', value: r.errors_total ?? r.errors.length, cls: r.errors.length ? 'bad' : '' },
        ]}
      />
      {(r.warnings ?? []).length > 0 && (
        <ul className="problems warn-list">
          {r.warnings!.map((w, i) => (
            <li key={i}>
              <span aria-hidden="true">⚠ </span>
              {faText(w)}
            </li>
          ))}
        </ul>
      )}
      {r.errors.length > 0 && (
        <div className="errors-box" role="alert">
          <b>
            {num(r.errors_total ?? r.errors.length)} ردیف خطا دارد و ذخیره نمی‌شود:
          </b>
          <ul className="problems">
            {r.errors.slice(0, 50).map((e, i) => (
              <li key={i}>
                {e.row != null && <span className="mchip">ردیف {faDigits(e.row)}</span>} {faText(e.message_fa)}
              </li>
            ))}
          </ul>
        </div>
      )}
      {rows.length > 0 && (
        <>
          <h3 className="sub-title">{num(rows.length)} ردیف نخست</h3>
          <div className="table-wrap" tabIndex={0} role="region" aria-label="پیش‌نمایش ردیف‌ها">
            <table className="data compact">
              <thead>
                <tr>
                  {cols.map((c) => (
                    <th key={c} scope="col" className={numeric.has(c) ? 'n' : 'ltr'}>
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((x, i) => (
                  <tr key={i}>
                    {cols.map((c) => (
                      <td key={c} className={numeric.has(c) ? 'n' : undefined}>
                        {cell(x[c])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
