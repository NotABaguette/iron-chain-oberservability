// Editors: bring global prices in from files (dry run, then apply), decide pending revisions,
// enter one value by hand with its evidence file, and see earlier imports.
import { useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { adminGlobal, isMissingRoute } from '../api/client';
import type { GlobalImportResult, GlobalRevision } from '../api/types';
import { Segmented, SelectField } from '../components/Controls';
import { Page } from '../components/Layout';
import { StatChips } from '../components/Health';
import { ServerUpdateNote } from '../components/Provenance';
import { Empty, errorText, Q } from '../components/States';
import { DASH, faDigits, faText, isoJ, jDate, num, pct } from '../fa';
import { useLocalParam } from '../lib/params';
import { instrumentLabel, useSeriesList, useSeriesName } from './Global';

const PRESET_LABEL: Record<string, string> = {
  platts_excel: 'پلاتس — Excel Add-In یا خروجی داشبورد',
  fastmarkets_excel: 'فست‌مارکتس — Excel یا داشبورد',
  generic: 'قالب عمومی این سامانه',
  world_bank_pink_sheet: 'بانک جهانی — Pink Sheet',
  fred_csv: 'FRED — CSV',
  ecb_csv: 'بانک مرکزی اروپا — CSV',
};
export const ROW_STATUS: Record<string, { label: string; cls: string; icon: string }> = {
  new: { label: 'جدید', cls: 'good', icon: '+' },
  unchanged: { label: 'بدون تغییر', cls: '', icon: '=' },
  revised: { label: 'بازبینی', cls: 'warn', icon: '≠' },
  rejected: { label: 'ردشده', cls: 'bad', icon: '✕' },
};

/** «۱۴۰۵/۰۹/۱۵» → «1405/09/15»: the API takes Latin digits. */
function latinDigits(s: string): string {
  return s.replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x6f0)).replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x660));
}

const TABS = [
  { key: 'upload', label: 'بارگذاری فایل' },
  { key: 'revisions', label: 'بازبینی‌ها' },
  { key: 'manual', label: 'ورود دستی' },
  { key: 'imports', label: 'بارگذاری‌های پیشین' },
];

export default function GlobalImport() {
  const [tab, setTab] = useLocalParam('tab', 'upload');
  const pending = useQuery({ queryKey: ['admin', 'global', 'revisions', 'pending'], queryFn: () => adminGlobal.revisions('pending') });
  if (pending.isError && isMissingRoute(pending.error))
    return (
      <Page title="بارگذاری قیمت‌های جهانی">
        <div className="panel">
          <ServerUpdateNote what="بارگذاری قیمت‌های جهانی" />
        </div>
      </Page>
    );
  const nPending = pending.data?.length ?? 0;
  return (
    <Page title="بارگذاری قیمت‌های جهانی" sub="هیچ عددی بدون فایل یا شاهد ذخیره نمی‌شود؛ مقدار تازه برای تاریخ ثبت‌شده منتظر تصمیم شما می‌ماند">
      <div className="controls">
        <Link className="btn small" to="/global">
          <span aria-hidden="true">→</span> قیمت‌های جهانی
        </Link>
      </div>
      <div className="tabs" role="tablist" aria-label="بخش‌های بارگذاری">
        {TABS.map((t) => (
          <button key={t.key} role="tab" id={`gtab-${t.key}`} aria-controls="gtab-panel" aria-selected={tab === t.key} onClick={() => setTab(t.key)}>
            {t.label}
            {t.key === 'revisions' && nPending > 0 && <span className="count-badge">{num(nPending)}</span>}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="gtab-panel" aria-labelledby={`gtab-${tab}`}>
        {tab === 'revisions' ? <Revisions /> : tab === 'manual' ? <Manual /> : tab === 'imports' ? <Imports /> : <Upload />}
      </div>
    </Page>
  );
}

// ------------------------------------------------------------------ file import
function Upload() {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [preset, setPreset] = useState('platts_excel');
  const [dateOrder, setDateOrder] = useState('');
  const [note, setNote] = useState('');
  const [inputKey, setInputKey] = useState(0);
  const args = (dry: boolean) => ({ file: file!, preset, dry_run: dry, date_order: dateOrder || undefined, note: note || undefined });
  const preview = useMutation({ mutationFn: () => adminGlobal.importFile(args(true)) });
  const apply = useMutation({
    mutationFn: () => adminGlobal.importFile(args(false)),
    onSuccess: () => qc.invalidateQueries(),
  });
  const reset = () => {
    preview.reset();
    apply.reset();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    apply.reset();
    preview.mutate();
  };
  const done = apply.data;
  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <h2>۱. فایل و قالب</h2>
          <span className="unit">.xlsx یا .csv تا ۲۰ مگابایت؛ ستون‌ها خودکار شناخته می‌شوند</span>
          <span className="spacer" />
          <a className="btn small" href={adminGlobal.templateUrl} download>
            دریافت قالب Excel (قالب عمومی)
          </a>
        </div>
        <form className="form-row" onSubmit={submit}>
          <label className="field">
            <span className="field-label">فایل</span>
            <input
              key={inputKey}
              type="file"
              accept=".xlsx,.csv"
              required
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                reset();
              }}
            />
          </label>
          <SelectField
            label="قالب فایل"
            value={preset}
            options={Object.entries(PRESET_LABEL).map(([value, label]) => ({ value, label }))}
            onChange={(v) => {
              setPreset(v);
              reset();
            }}
          />
          <SelectField
            label="ترتیب تاریخ‌های اسلش‌دار"
            value={dateOrder}
            options={[
              { value: '', label: 'خودکار' },
              { value: 'dmy', label: 'روز/ماه/سال' },
              { value: 'mdy', label: 'ماه/روز/سال' },
            ]}
            onChange={(v) => {
              setDateOrder(v);
              reset();
            }}
          />
          <label className="field" style={{ minWidth: 220 }}>
            <span className="field-label">یادداشت (اختیاری)</span>
            <input value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <button className="btn primary" type="submit" disabled={!file || preview.isPending}>
            {preview.isPending ? 'در حال بررسی…' : 'پیش‌نمایش (چیزی ذخیره نمی‌شود)'}
          </button>
        </form>
        {preview.isError && <ImportError e={preview.error} />}
      </div>
      {preview.data && !done && (
        <ImportPreview
          r={preview.data}
          action={
            <div className="form-row">
              <button className="btn primary" type="button" disabled={apply.isPending} onClick={() => apply.mutate()}>
                {apply.isPending ? 'در حال ذخیره…' : 'اعمال و ذخیره'}
              </button>
              <button className="btn" type="button" onClick={reset} disabled={apply.isPending}>
                انصراف
              </button>
              {apply.isError && <ImportError e={apply.error} />}
            </div>
          }
        />
      )}
      {done && (
        <div className="panel" role="status">
          <p className="form-ok">
            ذخیره شد (ورود شمارهٔ {faDigits(done.import_id ?? 0)}): {num(done.inserted)} مقدار جدید، {num(done.unchanged)} بدون تغییر، {num(done.revised)} بازبینی در انتظار تصمیم، {num(done.rejected)} ردشده.
          </p>
          <div className="form-row" style={{ marginTop: 8 }}>
            {done.revised > 0 && (
              <Link className="btn" to="/global/import?tab=revisions">
                رفتن به بازبینی‌ها
              </Link>
            )}
            <button
              className="btn"
              type="button"
              onClick={() => {
                reset();
                setFile(null);
                setInputKey((k) => k + 1);
              }}
            >
              فایل دیگر
            </button>
          </div>
        </div>
      )}
    </>
  );
}

function ImportError({ e }: { e: unknown }) {
  return (
    <p className="form-error wrap-any" role="alert" style={{ marginTop: 8 }}>
      {faText(errorText(e))}
    </p>
  );
}

function ImportPreview({ r, action }: { r: GlobalImportResult; action: ReactNode }) {
  const seriesName = useSeriesName();
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>۲. پیش‌نمایش</h2>
        <span className="unit">
          {num(r.rows)} ردیف خوانده شد · قالب <span className="ltr">{r.preset}</span> · <span className="ltr" title={r.sha256}>SHA-256 {r.sha256.slice(0, 12)}…</span>
        </span>
      </div>
      <StatChips
        items={[
          { label: 'جدید', value: r.inserted, cls: 'good' },
          { label: 'بدون تغییر', value: r.unchanged },
          { label: 'بازبینی (منتظر تصمیم)', value: r.revised, cls: r.revised ? 'warn' : '' },
          { label: 'ردشده', value: r.rejected, cls: r.rejected ? 'bad' : '' },
          ...(r.skipped ? [{ label: 'نادیده (خارج از فهرست)', value: r.skipped }] : []),
        ]}
      />
      {r.unknown_symbols.length > 0 && (
        <p className="note warn">
          نمادهای ناشناخته (در فهرست سری‌ها نیستند و ذخیره نمی‌شوند):{' '}
          {r.unknown_symbols.map((s) => (
            <span key={s} className="mchip ltr">
              {s}
            </span>
          ))}
        </p>
      )}
      {r.problems.length > 0 && (
        <details open={r.problems.length <= 5}>
          <summary className="form-error">{num(r.problems.length)} مشکل در فایل</summary>
          <ul className="problems">
            {r.problems.map((p, i) => (
              <li key={i}>
                {p.row_ref != null && <span className="ltr mchip">{String(p.row_ref)}</span>} {faText(p.message_fa)}
              </li>
            ))}
          </ul>
        </details>
      )}
      {r.preview.length > 0 && (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="پیش‌نمایش ردیف‌ها">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">ردیف</th>
                <th scope="col">سری</th>
                <th scope="col">نماد · باته</th>
                <th scope="col">تاریخ</th>
                <th scope="col" className="n">مقدار</th>
                <th scope="col" className="n">مقدار پیشین</th>
                <th scope="col">وضعیت</th>
              </tr>
            </thead>
            <tbody>
              {r.preview.map((p, i) => {
                const st = ROW_STATUS[p.status] ?? { label: p.status, cls: '', icon: '•' };
                return (
                  <tr key={i} className={p.status === 'rejected' ? 'flag' : undefined}>
                    <td className="ltr small">{p.row_ref ?? DASH}</td>
                    <td className="small" title={p.series ?? undefined}>
                      {p.series ? seriesName(p.series) : DASH}
                    </td>
                    <td className="ltr small">
                      {p.symbol ?? DASH} · {p.bate ?? DASH}
                    </td>
                    <td>{p.date ? faDigits(p.date) : DASH}</td>
                    <td className="n">{num(p.value, 2)}</td>
                    <td className="n">{p.old_value != null ? num(p.old_value, 2) : ''}</td>
                    <td>
                      <span className={`badge ${st.cls}`}>
                        <span aria-hidden="true">{st.icon}</span> {st.label}
                      </span>
                      {p.corrected && <span className="badge warn">اصلاحی</span>}
                      {p.message_fa && <div className="small muted wrap-cell narrow">{faText(p.message_fa)}</div>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {r.preview.length < r.rows && <p className="note small">{num(r.preview.length)} ردیف نخست نمایش داده شده است.</p>}
      <div style={{ marginTop: 10 }}>{action}</div>
    </div>
  );
}

// ------------------------------------------------------------------ revisions
function Revisions() {
  const qc = useQueryClient();
  const [status, setStatus] = useLocalParam('rstatus', 'pending');
  const q = useQuery({ queryKey: ['admin', 'global', 'revisions', status], queryFn: () => adminGlobal.revisions(status) });
  const decide = useMutation({
    mutationFn: ({ id, accept }: { id: number; accept: boolean }) => adminGlobal.decide(id, accept),
    onSuccess: () => qc.invalidateQueries(),
  });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>بازبینی‌ها</h2>
        <span className="unit">مقدار تازه برای تاریخی که مقدار داشت؛ با پذیرش، مقدار پیشین کنار می‌رود اما پاک نمی‌شود</span>
      </div>
      <div className="controls">
        <Segmented
          label="وضعیت"
          value={status}
          options={[
            { value: 'pending', label: 'در انتظار تصمیم' },
            { value: 'accepted', label: 'پذیرفته' },
            { value: 'rejected', label: 'ردشده' },
          ]}
          onChange={setStatus}
        />
      </div>
      {decide.isError && <ImportError e={decide.error} />}
      <Q q={q} isEmpty={(d) => d.length === 0} empty={<Empty title={status === 'pending' ? 'بازبینی در انتظاری نیست' : 'موردی نیست'} />}>
        {(rows) => (
          <div className="table-wrap tall" tabIndex={0} role="region" aria-label="بازبینی‌ها">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">سری و ابزار</th>
                  <th scope="col">تاریخ</th>
                  <th scope="col" className="n">مقدار پیشین</th>
                  <th scope="col" className="n">مقدار تازه</th>
                  <th scope="col" className="n">تغییر</th>
                  <th scope="col">ثبت</th>
                  <th scope="col" className="sticky-end">{status === 'pending' ? 'تصمیم' : 'تصمیم‌گیرنده'}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <RevisionRow key={r.id} r={r} busy={decide.isPending} onDecide={(accept) => decide.mutate({ id: r.id, accept })} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Q>
    </div>
  );
}

function RevisionRow({ r, busy, onDecide }: { r: GlobalRevision; busy: boolean; onDecide: (accept: boolean) => void }) {
  const seriesName = useSeriesName();
  const what = `${r.instrument.symbol} ${r.date}`;
  return (
    <tr>
      <td>
        <span className="small" title={r.series}>
          {seriesName(r.series)}
        </span>
        <div className="ltr small muted">
          {r.instrument.provider} · {r.instrument.symbol} · {r.instrument.bate}
        </div>
      </td>
      <td>{jDate(r.date)}</td>
      <td className="n">{num(r.old_value, 2)}</td>
      <td className="n">
        {num(r.new_value, 2)}
        {r.corrected && (
          <div>
            <span className="badge warn">اصلاحی ارائه‌دهنده</span>
          </div>
        )}
      </td>
      <td className="n">{pct(r.change_pct, true)}</td>
      <td className="small">
        {isoJ(r.recorded_at)}
        {r.import_id != null && <div className="muted">ورود {faDigits(r.import_id)}</div>}
      </td>
      <td className="sticky-end">
        {r.status === 'pending' || r.status == null ? (
          <span className="form-row" style={{ flexWrap: 'nowrap' }}>
            <button className="btn small primary" type="button" disabled={busy} onClick={() => onDecide(true)} aria-label={`پذیرش مقدار تازهٔ ${what}`}>
              پذیرش
            </button>
            <button className="btn small danger" type="button" disabled={busy} onClick={() => onDecide(false)} aria-label={`رد مقدار تازهٔ ${what}`}>
              رد
            </button>
          </span>
        ) : (
          <span className="small ltr">{r.decided_by ?? DASH}</span>
        )}
      </td>
    </tr>
  );
}

// ------------------------------------------------------------------ manual entry
function Manual() {
  const qc = useQueryClient();
  const list = useSeriesList();
  const [f, setF] = useState({ instrument: '', date: '', value: '', note: '' });
  const [evidence, setEvidence] = useState<File | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const body = (dry: boolean) => ({ instrument_id: Number(f.instrument), date: latinDigits(f.date.trim()), value: f.value.trim(), note: f.note.trim(), evidence: evidence!, dry_run: dry });
  const check = useMutation({ mutationFn: () => adminGlobal.manual(body(true)) });
  const save = useMutation({
    mutationFn: () => adminGlobal.manual(body(false)),
    onSuccess: () => {
      qc.invalidateQueries();
      check.reset();
      setF({ ...f, value: '', note: '' });
      setEvidence(null);
      setInputKey((k) => k + 1);
    },
  });
  const dateOk = /^\d{4}\/\d{2}\/\d{2}$/.test(latinDigits(f.date.trim()));
  const ready = !!f.instrument && dateOk && f.value.trim() !== '' && f.note.trim() !== '' && !!evidence;
  const change = (patch: Partial<typeof f>) => {
    setF({ ...f, ...patch });
    check.reset();
    save.reset();
  };
  const row = check.data?.preview[0];
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>ورود دستی یک مقدار</h2>
        <span className="unit">برای شاخصی که فایل خروجی ندارد؛ فایل شاهد (PDF، تصویر یا Excel منبع) الزامی است</span>
      </div>
      <form
        className="manual-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (ready) check.mutate();
        }}
      >
        <div className="field">
          <label className="field-label" htmlFor="m-inst">
            ابزار
          </label>
          <select id="m-inst" required value={f.instrument} onChange={(e) => change({ instrument: e.target.value })}>
            <option value="">— انتخاب —</option>
            {(list.data ?? []).map((s) => (
              <optgroup key={s.code} label={s.name_fa}>
                {s.instruments.map((i) => (
                  <option key={i.id} value={i.id}>
                    {instrumentLabel(i)} ({i.unit ?? i.currency})
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </div>
        <label className="field">
          <span className="field-label">تاریخ (شمسی)</span>
          <input className="ltr" required placeholder="۱۴۰۵/۰۹/۱۵" value={f.date} onChange={(e) => change({ date: e.target.value })} aria-invalid={f.date !== '' && !dateOk} />
        </label>
        <label className="field">
          <span className="field-label">مقدار (به واحد ابزار)</span>
          <input type="number" step="any" required value={f.value} onChange={(e) => change({ value: e.target.value })} />
        </label>
        <label className="field">
          <span className="field-label">یادداشت (منبع، شماره گزارش…)</span>
          <input required value={f.note} onChange={(e) => change({ note: e.target.value })} />
        </label>
        <label className="field">
          <span className="field-label">فایل شاهد (الزامی)</span>
          <input
            key={inputKey}
            type="file"
            required
            accept=".pdf,.png,.jpg,.jpeg,.xlsx"
            onChange={(e) => {
              setEvidence(e.target.files?.[0] ?? null);
              check.reset();
              save.reset();
            }}
          />
        </label>
        <div className="form-row">
          <button className="btn" type="submit" disabled={!ready || check.isPending}>
            بررسی
          </button>
          <button className="btn primary" type="button" disabled={!ready || !check.data || save.isPending} onClick={() => save.mutate()} title={!check.data ? 'ابتدا «بررسی» را بزنید' : undefined}>
            ثبت
          </button>
        </div>
      </form>
      {!ready && <p className="note small">همهٔ خانه‌ها، از جمله یادداشت و فایل شاهد، لازم‌اند.</p>}
      {check.isError && <ImportError e={check.error} />}
      {save.isError && <ImportError e={save.error} />}
      {row && (
        <p className="note" role="status">
          نتیجهٔ بررسی: <span className={`badge ${ROW_STATUS[row.status]?.cls ?? ''}`}>{ROW_STATUS[row.status]?.label ?? row.status}</span>
          {row.old_value != null && <> · مقدار پیشین {num(row.old_value, 2)}</>}
          {row.message_fa && <> · {faText(row.message_fa)}</>}
          {check.data!.problems.map((p, i) => (
            <span key={i} className="form-error"> {faText(p.message_fa)}</span>
          ))}
        </p>
      )}
      {save.isSuccess && (
        <p className="form-ok" role="status">
          ثبت شد (ورود شمارهٔ {faDigits(save.data.import_id ?? 0)}).
        </p>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ earlier imports
function Imports() {
  const q = useQuery({ queryKey: ['admin', 'global', 'imports'], queryFn: adminGlobal.imports });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>بارگذاری‌های پیشین</h2>
        <span className="unit">هر فایل یک بار پذیرفته می‌شود (بر پایهٔ SHA-256)</span>
      </div>
      <Q q={q} isEmpty={(d) => d.length === 0} empty={<Empty title="هنوز فایلی وارد نشده است" />}>
        {(rows) => (
          <div className="table-wrap tall" tabIndex={0} role="region" aria-label="بارگذاری‌های پیشین">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col" className="n">شماره</th>
                  <th scope="col">فایل</th>
                  <th scope="col">قالب</th>
                  <th scope="col">واردکننده</th>
                  <th scope="col">زمان</th>
                  <th scope="col" className="n">جدید</th>
                  <th scope="col" className="n">بدون تغییر</th>
                  <th scope="col" className="n">بازبینی</th>
                  <th scope="col" className="n">ردشده</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td className="n">{num(r.id)}</td>
                    <td>
                      <span className="ltr wrap-cell">{r.file_name ?? DASH}</span>
                      {r.evidence_file?.name && <div className="small muted">شاهد: <span className="ltr">{r.evidence_file.name}</span></div>}
                    </td>
                    <td className="ltr small">{r.preset ?? r.kind ?? DASH}</td>
                    <td className="ltr">{r.imported_by ?? DASH}</td>
                    <td className="small">{isoJ(r.imported_at)}</td>
                    <td className="n">{num(r.inserted)}</td>
                    <td className="n">{num(r.unchanged)}</td>
                    <td className="n">{num(r.revised)}</td>
                    <td className="n">{r.rejected ? <span className="down">{num(r.rejected)}</span> : num(0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Q>
    </div>
  );
}

