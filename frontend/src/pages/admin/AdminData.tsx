import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { admin } from '../../api/client';
import type { BalanceMeasure, Currency, ManualPrice, NationalStat, NationalStatInput, PriceBasis, RuleMarket, UnmappedName, UploadResult } from '../../api/types';
import { SelectField, Segmented } from '../../components/Controls';
import { DataTable } from '../../components/DataTable';
import { Empty, errorText, Q } from '../../components/States';
import { BASIS_LABEL, CURRENCY_LABEL, faDigits, jDate, MEASURE_LABEL, MONTHS_FA, num, RULE_MARKET_LABEL, RULE_SOURCE_LABEL, STATUS_LABEL } from '../../fa';
import { useMeta, useProductNames } from '../../lib/meta';
import { useLocalParam } from '../../lib/params';
import { MutationMsg, useProductOptions } from './shared';

// ------------------------------------------------------------------ mapping review queue
/** The backend matches `pattern` against the normalised name: Persian digits → Latin, ي/ك unified, half-spaces removed. */
export function normaliseName(s: string): string {
  return s
    .replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d)))
    .replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)))
    .replace(/ي/g, 'ی')
    .replace(/ك/g, 'ک')
    .replace(/‌/g, '');
}
/** A regular expression that matches exactly this raw name (special characters escaped). */
export function literalPattern(raw: string): string {
  return '^' + normaliseName(raw).trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '$';
}
function patternError(p: string): string | null {
  if (!p) return null;
  try {
    new RegExp(p);
    return null;
  } catch (e) {
    return (e as Error).message;
  }
}

export function MappingQueue() {
  const [source, setSource] = useLocalParam('msource', 'ime');
  const q = useQuery({ queryKey: ['admin', 'unmapped', source], queryFn: () => admin.unmapped(source) });
  // the row leaves the queue once its rule maps it, so the confirmation is shown above the table
  const [created, setCreated] = useState<{ raw: string; rows: number } | null>(null);
  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <h2>نام‌های نگاشت‌نشده</h2>
          <span className="unit">نام کالا/محصول از منبع که به هیچ محصول مرجعی وصل نیست؛ با ساختن قاعده، ردیف‌های موجود و آینده نگاشت می‌شوند</span>
        </div>
        <div className="controls">
          <Segmented
            label="منبع"
            value={source}
            options={[
              { value: 'ime', label: 'بورس کالا' },
              { value: 'codal', label: 'کدال' },
            ]}
            onChange={setSource}
          />
        </div>
        <p className="note">
          «الگو» یک عبارت منظم (regex) است که روی نام نرمال‌شده (ارقام لاتین، ی و ک یکسان، بدون نیم‌فاصله) و بدون حساسیت به حروف بزرگ و کوچک بررسی می‌شود.
          پیش‌فرض، دقیقاً همان نام است؛ برای پوشش چند نام آن را کوتاه کنید (مثلاً <span className="ltr">میلگرد|A3</span>). «دسته» دقیق است یا پیشوندی که با * تمام شود.
        </p>
        {created && (
          <p className="form-ok" role="status">
            قاعده برای «{created.raw}» ساخته شد؛ {faDigits(created.rows)} ردیف نگاشت شد.
          </p>
        )}
        <Q q={q} isEmpty={(d) => d.length === 0} empty={<Empty title="صف نگاشت خالی است" hint="همه نام‌های دریافتی از این منبع به محصولی نگاشت شده‌اند." />}>
          {(rows) => (
            <div className="table-wrap tall">
              <table className="data">
                <thead>
                  <tr>
                    <th>نام خام</th>
                    <th>شرکت</th>
                    <th className="n">تعداد</th>
                    <th>آخرین بار</th>
                    <th>دسته</th>
                    <th>الگو (regex)</th>
                    <th>محصول</th>
                    <th>بازار</th>
                    <th>اولویت</th>
                    <th>شاخص</th>
                    <th className="sticky-end" />
                  </tr>
                </thead>
                <tbody>
                  {[...rows]
                    .sort((a, b) => b.count - a.count)
                    .map((r) => (
                      <MappingRow key={`${r.source}|${r.raw_name}|${r.category ?? ''}|${r.company ?? ''}`} r={r} onCreated={(rows) => setCreated({ raw: r.raw_name, rows })} />
                    ))}
                </tbody>
              </table>
            </div>
          )}
        </Q>
      </div>
      <RulesList source={source} />
    </>
  );
}

function MappingRow({ r, onCreated }: { r: UnmappedName; onCreated: (mappedRows: number) => void }) {
  const qc = useQueryClient();
  const products = useProductOptions();
  const [category, setCategory] = useState(r.category ?? '');
  const [pattern, setPattern] = useState(() => literalPattern(r.raw_name));
  const [product, setProduct] = useState('');
  const [market, setMarket] = useState('');
  const [priority, setPriority] = useState('10');
  const [bench, setBench] = useState(false);
  const err = patternError(pattern);
  const m = useMutation({
    mutationFn: () =>
      admin.addRule({
        source: r.source,
        category: category.trim() || null,
        pattern: pattern.trim() || null,
        company: r.company,
        product,
        market: (market || null) as RuleMarket | null,
        is_benchmark: bench,
        priority: Number(priority) || 0,
        note: `از صف نگاشت: ${r.raw_name}`,
      }),
    onSuccess: (res) => {
      onCreated(res.mapped_rows);
      qc.invalidateQueries();
    },
  });
  return (
    <tr>
      <td style={{ whiteSpace: 'normal', minWidth: 130 }}>{r.raw_name}</td>
      <td>{r.company ?? ''}</td>
      <td className="n">{num(r.count)}</td>
      <td>{jDate(r.last_seen)}</td>
      <td>
        <input className="ltr" aria-label="دسته" value={category} onChange={(e) => setCategory(e.target.value)} style={{ width: 80 }} />
      </td>
      <td>
        <input aria-label="الگوی قاعده (عبارت منظم)" value={pattern} onChange={(e) => setPattern(e.target.value)} style={{ width: 150 }} aria-invalid={!!err} />
        {err && <div className="form-error small">الگو نامعتبر است</div>}
      </td>
      <td>
        <select aria-label="محصول" value={product} onChange={(e) => setProduct(e.target.value)} style={{ maxWidth: 150 }}>
          <option value="">— انتخاب —</option>
          {products.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </select>
      </td>
      <td>
        <select aria-label="بازار" value={market} onChange={(e) => setMarket(e.target.value)}>
          <option value="">هر بازار</option>
          {Object.entries(RULE_MARKET_LABEL).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
      </td>
      <td>
        <input type="number" aria-label="اولویت" value={priority} onChange={(e) => setPriority(e.target.value)} style={{ width: 64 }} />
      </td>
      <td style={{ textAlign: 'center' }}>
        <input type="checkbox" aria-label="شاخص قیمت محصول" checked={bench} onChange={(e) => setBench(e.target.checked)} />
      </td>
      <td className="sticky-end">
        <button className="btn small primary" disabled={!product || (!pattern.trim() && !category.trim()) || !!err || m.isPending} onClick={() => m.mutate()}>
          ایجاد قاعده
        </button>
        {m.isSuccess && <div className="form-ok small">{faDigits(m.data.mapped_rows)} ردیف نگاشت شد</div>}
        {m.isError && <div className="form-error small" style={{ whiteSpace: 'normal', maxWidth: 220 }}>{errorText(m.error)}</div>}
      </td>
    </tr>
  );
}

function RulesList({ source }: { source: string }) {
  const qc = useQueryClient();
  const names = useProductNames();
  const q = useQuery({ queryKey: ['admin', 'rules', source], queryFn: () => admin.rules(source) });
  const del = useMutation({ mutationFn: (id: number) => admin.deleteRule(id), onSuccess: () => qc.invalidateQueries() });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>قاعده‌های نگاشت — {RULE_SOURCE_LABEL[source] ?? source}</h2>
        <span className="unit">به ترتیب اولویت (بیشتر = زودتر) · حذف قاعده، نگاشت را با قاعده‌های باقی‌مانده دوباره اجرا می‌کند</span>
      </div>
      {del.isSuccess && <p className="form-ok">قاعده حذف شد؛ {faDigits(del.data.mapped_rows)} ردیف دوباره نگاشت شد.</p>}
      <MutationMsg m={del} />
      <Q q={q} isEmpty={(d) => d.length === 0} empty={<Empty title="قاعده‌ای برای این منبع نیست" />}>
        {(rows) => (
          <DataTable
            caption="قاعده‌های نگاشت"
            tall
            rows={rows}
            rowKey={(r) => String(r.id)}
            columns={[
              { key: 'id', label: 'شناسه', numeric: true, render: (r) => num(r.id) },
              { key: 'c', label: 'دسته', render: (r) => <span className="ltr">{r.category ?? ''}</span> },
              { key: 'p', label: 'الگو', render: (r) => <span className="ltr">{r.pattern ?? ''}</span> },
              { key: 'co', label: 'شرکت', render: (r) => r.company ?? '' },
              { key: 'pr', label: 'محصول', render: (r) => names(r.product) },
              { key: 'm', label: 'بازار', render: (r) => (r.market ? RULE_MARKET_LABEL[r.market] ?? r.market : '') },
              { key: 'b', label: 'شاخص', render: (r) => (r.is_benchmark ? '✓' : '') },
              { key: 'pri', label: 'اولویت', numeric: true, render: (r) => num(r.priority) },
              { key: 'n', label: 'یادداشت', render: (r) => <span style={{ whiteSpace: 'normal' }}>{r.note ?? ''}</span> },
              {
                key: 'd',
                label: '',
                stickyEnd: true,
                render: (r) => (
                  <button
                    className="btn small danger"
                    disabled={del.isPending}
                    onClick={() => confirm(`قاعده ${r.id} حذف شود؟ ردیف‌ها با قاعده‌های باقی‌مانده دوباره نگاشت می‌شوند.`) && del.mutate(r.id)}
                  >
                    حذف
                  </button>
                ),
              },
            ]}
          />
        )}
      </Q>
    </div>
  );
}

// ------------------------------------------------------------------ national statistics
const MEASURES: BalanceMeasure[] = ['production', 'import', 'export', 'consumption'];

export function NationalStats() {
  const qc = useQueryClient();
  const products = useProductOptions();
  const [product, setProduct] = useLocalParam('nproduct', 'billet');
  const [yearS, setYear] = useLocalParam('nyear', '1405');
  const year = Number(yearS);
  const q = useQuery({ queryKey: ['admin', 'national', product, year], queryFn: () => admin.nationalStats({ product, year }) });
  const [grid, setGrid] = useState<Record<string, string>>({});
  const [note, setNote] = useState('گزارش ماهانه انجمن تولیدکنندگان فولاد');
  const cellKey = (month: number, m: BalanceMeasure) => `${month}|${m}`;
  const existing = useMemo(() => {
    const map = new Map<string, NationalStat>();
    for (const r of q.data ?? []) map.set(cellKey(r.month, r.measure), r);
    return map;
  }, [q.data]);
  useEffect(() => {
    const g: Record<string, string> = {};
    for (const [k, r] of existing) g[k] = r.cumulative_value == null ? '' : String(r.cumulative_value);
    setGrid(g);
  }, [existing]);

  const changed: NationalStatInput[] = [];
  for (let month = 1; month <= 12; month++)
    for (const m of MEASURES) {
      const k = cellKey(month, m);
      const v = grid[k];
      if (v == null || v === '') continue;
      const old = existing.get(k);
      if (old && String(old.cumulative_value) === v) continue;
      changed.push({ product, year, month, measure: m, cumulative_value: Number(v), source_note: note || null });
    }
  const drafts = (q.data ?? []).filter((r) => r.status === 'draft');
  const approved = (q.data ?? []).filter((r) => r.status === 'approved');

  const save = useMutation({ mutationFn: () => admin.saveNationalStats(changed), onSuccess: () => qc.invalidateQueries() });
  const approve = useMutation({ mutationFn: () => admin.approveNationalStats(drafts.map((r) => r.id)), onSuccess: () => qc.invalidateQueries() });
  const unapprove = useMutation({ mutationFn: () => admin.unapproveNationalStats(approved.map((r) => r.id)), onSuccess: () => qc.invalidateQueries() });
  const del = useMutation({ mutationFn: (id: number) => admin.deleteNationalStat(id), onSuccess: () => qc.invalidateQueries() });
  const meta = useMeta();
  const lastYear = Number((meta.data?.months.max ?? '1405/01').slice(0, 4));
  const years = Array.from({ length: lastYear - 1386 }, (_, i) => lastYear - i);

  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <h2>ورود آمار ملی</h2>
          <span className="unit">مقادیر تجمعی از ابتدای سال (تن)، همان‌طور که در گزارش انجمن آمده است؛ مقدار ماهانه از تفاضل محاسبه می‌شود</span>
        </div>
        <div className="controls">
          <SelectField label="محصول" value={product} options={products} onChange={setProduct} />
          <SelectField label="سال" value={yearS} options={years.map((y) => ({ value: String(y), label: faDigits(y) }))} onChange={setYear} />
          <label className="field" style={{ minWidth: 260 }}>
            <span className="field-label">منبع / یادداشت</span>
            <input value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
        </div>
        <Q q={q}>
          {() => (
            <>
              <div className="table-wrap tall">
                <table className="data">
                  <thead>
                    <tr>
                      <th>ماه</th>
                      {MEASURES.map((m) => (
                        <th key={m} className="n">
                          {MEASURE_LABEL[m]} (تجمعی)
                        </th>
                      ))}
                      <th>وضعیت</th>
                    </tr>
                  </thead>
                  <tbody>
                    {MONTHS_FA.map((name, i) => {
                      const month = i + 1;
                      const statuses = MEASURES.map((m) => existing.get(cellKey(month, m))?.status).filter(Boolean);
                      const nDraft = statuses.filter((s) => s === 'draft').length;
                      return (
                        <tr key={month}>
                          <td>{name}</td>
                          {MEASURES.map((m) => {
                            const k = cellKey(month, m);
                            return (
                              <td key={m} className="n">
                                <input
                                  type="number"
                                  min="0"
                                  aria-label={`${MEASURE_LABEL[m]} تجمعی تا ${name}`}
                                  value={grid[k] ?? ''}
                                  onChange={(e) => setGrid({ ...grid, [k]: e.target.value })}
                                  style={existing.get(k)?.status === 'draft' ? { borderColor: 'var(--warning)' } : undefined}
                                />
                              </td>
                            );
                          })}
                          <td>
                            {statuses.length === 0 ? (
                              <span className="muted small">خالی</span>
                            ) : nDraft > 0 ? (
                              <span className="badge warn">{faDigits(nDraft)} {STATUS_LABEL.draft}</span>
                            ) : (
                              <span className="badge good">✓ {STATUS_LABEL.approved}</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="form-row" style={{ marginTop: 10 }}>
                <button className="btn primary" disabled={changed.length === 0 || save.isPending} onClick={() => save.mutate()}>
                  ذخیره به‌صورت پیش‌نویس ({faDigits(changed.length)} خانه)
                </button>
                <button className="btn" disabled={drafts.length === 0 || approve.isPending || changed.length > 0} onClick={() => approve.mutate()} title={changed.length > 0 ? 'ابتدا تغییرات را ذخیره کنید' : undefined}>
                  تأیید پیش‌نویس‌ها ({faDigits(drafts.length)})
                </button>
                <button
                  className="btn"
                  disabled={approved.length === 0 || unapprove.isPending}
                  onClick={() => confirm('ردیف‌های تأییدشده این سال به پیش‌نویس برگردند؟ تا تأیید دوباره در «تولید و مصرف» دیده نمی‌شوند.') && unapprove.mutate()}
                >
                  بازگرداندن به پیش‌نویس ({faDigits(approved.length)})
                </button>
                <MutationMsg m={save} ok="ذخیره شد" />
                <MutationMsg m={approve} ok="تأیید شد" />
                <MutationMsg m={unapprove} ok="به پیش‌نویس برگشت" />
              </div>
              <p className="note">فقط ردیف‌های تأییدشده در صفحه «تولید و مصرف» دیده می‌شوند.</p>
              {(q.data ?? []).length > 0 && (
                <details style={{ marginTop: 8 }}>
                  <summary>ردیف‌های ثبت‌شده ({faDigits((q.data ?? []).length)}) — حذف تکی</summary>
                  <MutationMsg m={del} />
                  <DataTable
                    caption="ردیف‌های آمار ملی"
                    tall
                    rows={q.data ?? []}
                    rowKey={(r) => String(r.id)}
                    columns={[
                      { key: 'm', label: 'ماه', render: (r) => MONTHS_FA[r.month - 1] },
                      { key: 'ms', label: 'شاخص', render: (r) => MEASURE_LABEL[r.measure] ?? r.measure },
                      { key: 'v', label: 'تجمعی (تن)', numeric: true, render: (r) => num(r.cumulative_value) },
                      { key: 's', label: 'وضعیت', render: (r) => <span className={`badge ${r.status === 'approved' ? 'good' : 'warn'}`}>{STATUS_LABEL[r.status]}</span> },
                      { key: 'n', label: 'منبع', render: (r) => r.source_note ?? '' },
                      {
                        key: 'd',
                        label: '',
                        stickyEnd: true,
                        render: (r) => (
                          <button className="btn small danger" disabled={del.isPending} onClick={() => confirm('این ردیف حذف شود؟') && del.mutate(r.id)}>
                            حذف
                          </button>
                        ),
                      },
                    ]}
                  />
                </details>
              )}
            </>
          )}
        </Q>
      </div>
      <UploadPanel
        title="بارگذاری فایل آمار ملی"
        hint="ستون‌ها: product, year, month, measure, cumulative_value, source_note — ردیف‌ها به‌صورت پیش‌نویس ذخیره می‌شوند."
        upload={admin.uploadNationalStats}
        template="/api/admin/national-stats/template"
      />
    </>
  );
}

function UploadPanel({ title, hint, upload, template }: { title: string; hint: string; upload: (f: File) => Promise<UploadResult>; template: string }) {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const m = useMutation({ mutationFn: (f: File) => upload(f), onSuccess: () => qc.invalidateQueries() });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>{title}</h2>
        <span className="unit">{hint}</span>
      </div>
      <form
        className="form-row"
        onSubmit={(e) => {
          e.preventDefault();
          if (file) m.mutate(file);
        }}
      >
        <input type="file" accept=".csv,.xlsx" aria-label="انتخاب فایل" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <button className="btn primary" type="submit" disabled={!file || m.isPending}>
          بارگذاری
        </button>
        <a className="btn" href={template} download>
          دریافت قالب Excel
        </a>
        <MutationMsg m={m} />
      </form>
      {m.data && (
        <div style={{ marginTop: 8 }}>
          <p className="form-ok">{faDigits(m.data.rows)} ردیف خوانده شد.</p>
          {m.data.errors.length > 0 && (
            <ul className="form-error small">
              {m.data.errors.map((e, i) => (
                <li key={i}>{e}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ manual prices (bazaar / global)
export function ManualPrices() {
  const qc = useQueryClient();
  const meta = useMeta();
  const products = useProductOptions();
  const [source, setSource] = useLocalParam('psource', 'bazaar');
  const [filter, setFilter] = useLocalParam('pproduct', '');
  const q = useQuery({ queryKey: ['admin', 'prices', source, filter], queryFn: () => admin.prices({ source, product: filter || undefined }) });
  const [f, setF] = useState({ product: 'rebar', date: meta.data?.freshness.find((x) => x.source === 'fx')?.last_date ?? '', price: '', currency: 'IRR' as Currency, basis: 'ex_vat' as PriceBasis, location: '', note: '' });
  const add = useMutation({
    mutationFn: () =>
      admin.addPrices([
        { product: f.product, source: source as ManualPrice['source'], date: f.date, price: Number(f.price), currency: f.currency, basis: f.basis, location: f.location || null, note: f.note || null },
      ]),
    onSuccess: () => {
      setF({ ...f, price: '' });
      qc.invalidateQueries();
    },
  });
  const del = useMutation({ mutationFn: (id: number) => admin.deletePrice(id), onSuccess: () => qc.invalidateQueries() });
  const name = (c: string) => products.find((p) => p.value === c)?.label ?? c;
  const dateOk = /^\d{4}\/\d{2}\/\d{2}$/.test(f.date);
  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <h2>قیمت‌های دستی</h2>
          <span className="unit">بازار آزاد و شاخص‌های جهانی که خوراک خودکار ندارند</span>
        </div>
        <div className="controls">
          <Segmented
            label="منبع"
            value={source}
            options={[
              { value: 'bazaar', label: 'بازار آزاد' },
              { value: 'global', label: 'جهانی' },
            ]}
            onChange={setSource}
          />
          <SelectField label="فیلتر محصول" value={filter} options={[{ value: '', label: 'همه' }, ...products]} onChange={setFilter} />
        </div>
        <form
          className="form-row"
          style={{ marginBottom: 12 }}
          onSubmit={(e) => {
            e.preventDefault();
            if (dateOk) add.mutate();
          }}
        >
          <SelectField label="محصول" value={f.product} options={products} onChange={(v) => setF({ ...f, product: v })} />
          <label className="field">
            <span className="field-label">تاریخ (۱۴۰۵/۰۹/۱۵)</span>
            <input className="ltr" required pattern="\d{4}/\d{2}/\d{2}" placeholder="1405/09/15" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} style={{ width: 120 }} />
          </label>
          <label className="field">
            <span className="field-label">قیمت هر تن</span>
            <input type="number" min="0" step="any" required value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} />
          </label>
          <SelectField label="ارز" value={f.currency} options={Object.entries(CURRENCY_LABEL).map(([value, label]) => ({ value, label }))} onChange={(v) => setF({ ...f, currency: v as Currency })} />
          <SelectField label="مبنا" value={f.basis} options={Object.entries(BASIS_LABEL).map(([value, label]) => ({ value, label }))} onChange={(v) => setF({ ...f, basis: v as PriceBasis })} />
          <label className="field">
            <span className="field-label">محل</span>
            <input value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} style={{ width: 120 }} />
          </label>
          <label className="field">
            <span className="field-label">یادداشت (تحویل، استاندارد…)</span>
            <input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
          </label>
          <button className="btn primary" type="submit" disabled={add.isPending || !dateOk}>
            افزودن
          </button>
          <MutationMsg m={add} ok="افزوده شد" />
        </form>
        <Q
          q={q}
          isEmpty={(d) => d.length === 0}
          empty={<Empty title={`هنوز قیمتی برای «${source === 'bazaar' ? 'بازار آزاد' : 'جهانی'}» ثبت نشده است`} hint="از فرم بالا یا با بارگذاری فایل وارد کنید." />}
        >
          {(rows) => (
            <DataTable
              caption="قیمت‌های دستی"
              tall
              rows={rows}
              rowKey={(r) => String(r.id)}
              columns={[
                { key: 'p', label: 'محصول', render: (r) => name(r.product) },
                { key: 'd', label: 'تاریخ', render: (r) => jDate(r.date) },
                { key: 'v', label: 'قیمت هر تن', numeric: true, render: (r) => num(r.price, r.currency === 'USD' ? 1 : 0) },
                { key: 'c', label: 'ارز', render: (r) => CURRENCY_LABEL[r.currency] ?? r.currency },
                { key: 'b', label: 'مبنا', render: (r) => BASIS_LABEL[r.basis] ?? r.basis },
                { key: 'l', label: 'محل', render: (r) => r.location ?? '' },
                { key: 'n', label: 'یادداشت', render: (r) => r.note ?? '' },
                {
                  key: 'del',
                  label: '',
                  stickyEnd: true,
                  render: (r) => (
                    <button className="btn small danger" disabled={del.isPending} onClick={() => confirm('این قیمت حذف شود؟') && del.mutate(r.id)}>
                      حذف
                    </button>
                  ),
                },
              ]}
            />
          )}
        </Q>
      </div>
      <UploadPanel
        title="بارگذاری فایل قیمت"
        hint="ستون‌ها: product، source (bazaar|global)، date (1405/09/15)، price (هر تن)، currency (IRR|USD)، basis (ex_vat|inc_vat)، location، note"
        upload={admin.uploadPrices}
        template="/api/admin/prices/template"
      />
    </>
  );
}
