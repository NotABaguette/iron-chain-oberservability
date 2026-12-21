// «منبع»: where a number comes from. One small button per card or chart opens a side drawer loaded
// from /api/provenance (contract: «Provenance references»). Ratios and margins list their parts;
// each part opens its own provenance in the same drawer, one level at a time, with a back button.
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ApiError, getProvenance, isMissingRoute, provQuery } from '../api/client';
import type { Num, OtherGroup, Provenance, ProvComponent, ProvEvidence, ProvRef } from '../api/types';
import { BASIS_LABEL, CURRENCY_LABEL, DASH, faDigits, faText, isoJ, jDate, MARKET_LABEL, millionRial, num, pct, pctFrac, rial, tons, usd } from '../fa';
import { useProductNames } from '../lib/meta';
import { SelectField } from './Controls';
import { Drawer } from './Dialog';
import { ErrorState, Loading } from './States';

/** Ticker of the reference billet's company (the «شمش فخوز» references of the API). */
export const KHUZESTAN = 'فخوز';

export interface ProvOption {
  value: string;
  label: string;
}
/** A choice shown at the top of the drawer (e.g. which product, which month). */
export interface ProvDim {
  key: string;
  label: string;
  /** Options, possibly depending on the choices made in the dimensions before this one. */
  options: ProvOption[] | ((vals: Record<string, string>) => ProvOption[]);
  initial?: string;
}
export interface ProvTarget {
  /** What the button is about, e.g. «قیمت میلگرد» — the drawer's title and the button's label. */
  label: string;
  dims?: ProvDim[];
  build: (vals: Record<string, string>) => ProvRef | null;
}

/** A target with one fixed reference. */
export function provFixed(label: string, ref: ProvRef): ProvTarget {
  return { label, build: () => ref };
}

/** Months (or days) that carry a value, most recent first, as drawer options. */
export function periodOptions(x: string[], data?: Num[]): ProvOption[] {
  const out: ProvOption[] = [];
  for (let i = x.length - 1; i >= 0; i--) {
    if (data && data[i] == null) continue;
    out.push({ value: x[i], label: x[i].length > 7 ? faDigits(x[i]) : jDate(x[i]) });
  }
  return out;
}

/** `ym` for a month, `day` for a Jalali day. */
export function periodParam(p: string): { ym: string } | { day: string } {
  return p.length > 7 ? { day: p } : { ym: p };
}

const OpenCtx = createContext<(t: ProvTarget) => void>(() => {});

export function ProvenanceProvider({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<{ t: ProvTarget; n: number } | null>(null);
  const counter = useRef(0);
  return (
    <OpenCtx.Provider value={(t) => setTarget({ t, n: ++counter.current })}>
      {children}
      {target && <ProvenanceDrawer key={target.n} target={target.t} onClose={() => setTarget(null)} />}
    </OpenCtx.Provider>
  );
}

function SourceIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
      <path d="M4 1.5h5.5L13 5v9.5H4z" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
      <path d="M9.5 1.5V5H13M6.2 8h4.6M6.2 10.5h4.6" fill="none" stroke="currentColor" strokeWidth="1.4" />
    </svg>
  );
}

/** The small «منبع» button. `target` is evaluated on click. */
export function ProvButton({ target, className }: { target: ProvTarget | null; className?: string }) {
  const open = useContext(OpenCtx);
  if (!target) return null;
  return (
    <button type="button" className={`btn small prov-btn${className ? ` ${className}` : ''}`} aria-haspopup="dialog" aria-label={`منبع: ${target.label}`} title={`منبع و روش محاسبه: ${target.label}`} onClick={() => open(target)}>
      <SourceIcon />
      منبع
    </button>
  );
}

function resolveVals(dims: ProvDim[] | undefined, vals: Record<string, string>): { vals: Record<string, string>; opts: ProvOption[][] } {
  const acc: Record<string, string> = {};
  const opts: ProvOption[][] = [];
  for (const d of dims ?? []) {
    const o = typeof d.options === 'function' ? d.options(acc) : d.options;
    opts.push(o);
    const want = vals[d.key] ?? d.initial;
    acc[d.key] = o.some((x) => x.value === want) ? (want as string) : (o[0]?.value ?? '');
  }
  return { vals: acc, opts };
}

function ProvenanceDrawer({ target, onClose }: { target: ProvTarget; onClose: () => void }) {
  const [raw, setRaw] = useState<Record<string, string>>({});
  const [stack, setStack] = useState<{ ref: ProvRef; label: string }[]>([]);
  const { vals, opts } = resolveVals(target.dims, raw);
  const root = target.build(vals);
  const current = stack.length ? stack[stack.length - 1].ref : root;
  const bodyTop = useRef<HTMLDivElement>(null);
  const backBtn = useRef<HTMLButtonElement>(null);
  const depth = stack.length;
  const prevDepth = useRef(0);
  // Going one level deeper puts focus on «بازگشت»; coming back to the top puts it on the top of the panel.
  useEffect(() => {
    if (depth > 0) backBtn.current?.focus();
    else if (prevDepth.current > 0) bodyTop.current?.focus();
    prevDepth.current = depth;
  }, [depth]);
  const back = () => setStack((s) => s.slice(0, -1));
  return (
    <Drawer
      open
      title={`منبع: ${target.label}`}
      onClose={onClose}
      head={
        depth > 0 ? (
          <button ref={backBtn} type="button" className="btn small" onClick={back}>
            <span aria-hidden="true">→</span> بازگشت
          </button>
        ) : undefined
      }
    >
      <div ref={bodyTop} tabIndex={-1} className="prov-top" aria-live="polite">
        {depth > 0 && (
          <p className="prov-crumbs small muted">
            {[target.label, ...stack.map((s) => s.label)].map((l, i, all) => (
              <span key={i}>
                {l}
                {i < all.length - 1 && <span aria-hidden="true"> ‹ </span>}
              </span>
            ))}
          </p>
        )}
      </div>
      {depth === 0 && target.dims && target.dims.length > 0 && (
        <div className="controls prov-dims">
          {target.dims.map((d, i) => (
            <SelectField key={d.key} label={d.label} value={vals[d.key]} options={opts[i].length ? opts[i] : [{ value: '', label: 'بدون داده' }]} onChange={(v) => setRaw({ ...vals, [d.key]: v })} disabled={opts[i].length === 0} />
          ))}
        </div>
      )}
      {current ? (
        <ProvDoc pref={current} onOpen={(ref, label) => setStack((s) => [...s, { ref, label }])} />
      ) : (
        <div className="state">
          <span className="state-title">برای این انتخاب عددی نیست</span>
        </div>
      )}
    </Drawer>
  );
}

// ------------------------------------------------------------------ one document
export function ServerUpdateNote({ what }: { what?: string }) {
  return (
    <div className="state update-note" role="status">
      <span className="state-title">
        <span aria-hidden="true">⚠ </span>این سرور نیاز به به‌روزرسانی دارد
      </span>
      <span>
        {what ?? 'این بخش'} در نسخه‌ای از برنامه که روی سرور نصب است هنوز وجود ندارد. پس از نصب بستهٔ تازه روی سرور (README، بخش «Updating to a new bundle») در دسترس می‌شود.
      </span>
    </div>
  );
}

function ProvDoc({ pref, onOpen }: { pref: ProvRef; onOpen: (r: ProvRef, label: string) => void }) {
  const key = provQuery(pref);
  const q = useQuery({ queryKey: ['provenance', key], queryFn: () => getProvenance(pref), staleTime: 5 * 60_000 });
  if (q.isPending) return <Loading text="دریافت منبع…" />;
  if (q.isError) {
    if (isMissingRoute(q.error)) return <ServerUpdateNote what="نمایش منبع عددها" />;
    if (q.error instanceof ApiError && (q.error.status === 404 || q.error.status === 422))
      return (
        <div className="state" role="status">
          <span className="state-title">{q.error.status === 404 ? 'برای این انتخاب مقداری ثبت نشده است' : 'این انتخاب پذیرفته نشد'}</span>
          <span>{faText(q.error.message)}</span>
        </div>
      );
    return <ErrorState error={q.error} retry={() => q.refetch()} />;
  }
  return <ProvBody d={q.data} pref={pref} onOpen={onOpen} />;
}

/** A provenance value with its unit, as the rest of the site formats it. */
export function provValue(v: Num, unit: string): string {
  if (v == null) return DASH;
  switch (unit) {
    case 'rial_per_ton':
      return `${millionRial(v)} میلیون ریال/تن`;
    case 'usd_per_ton':
      return `${usd(v)} دلار/تن`;
    case 'rial':
      return `${rial(v)} ریال`;
    case 'ratio':
      return pctFrac(v);
    case 'pct':
      return pct(v);
    case 'ton':
      return `${tons(v)} تن`;
    case 'million_rial':
      return `${num(v)} میلیون ریال`;
    case 'count':
    case 'score':
    case 'percentile':
      return num(v, 1);
    default:
      return `${num(v, 2)} ${unit}`;
  }
}

function ProvBody({ d, pref, onOpen }: { d: Provenance; pref: ProvRef; onOpen: (r: ProvRef, label: string) => void }) {
  const p = d.period;
  const range = p.day ? faDigits(p.day) : p.from && p.to ? `${faDigits(p.from)} تا ${faDigits(p.to)}` : jDate(p.ym);
  return (
    <div className="prov-doc">
      <h3 className="prov-title">{faText(d.title_fa)}</h3>
      <div className="prov-value">
        <span className="tnum">{provValue(d.value, d.unit)}</span>
        {d.unit === 'rial_per_ton' && d.value != null && <span className="small muted"> ({rial(d.value)} ریال)</span>}
      </div>
      <dl className="prov-meta">
        <dt>روش</dt>
        <dd>{faText(d.method_fa)}</dd>
        <dt>منبع</dt>
        <dd>
          {d.source.url ? (
            <a href={d.source.url} target="_blank" rel="noopener noreferrer">
              {d.source.name_fa} ↗
            </a>
          ) : (
            d.source.name_fa
          )}
        </dd>
        <dt>دوره</dt>
        <dd>{range}</dd>
        <dt>آخرین تغییر داده</dt>
        <dd>{isoJ(d.updated_at)}</dd>
        {d.attribution && (
          <>
            <dt>استناد</dt>
            <dd className="ltr">{d.attribution}</dd>
          </>
        )}
        {d.spec?.text && (
          <>
            <dt>مشخصات</dt>
            <dd className="ltr">{d.spec.text}</dd>
          </>
        )}
      </dl>
      {d.other_group && <OtherGroupLine g={d.other_group} unit={d.unit} onOpen={() => onOpen({ ...(d.ref ?? pref), settlement: d.other_group!.settlement }, `گروه ${d.other_group!.settlement_fa}`)} />}
      <Evidence ev={d.evidence} />
      {d.components.length > 0 && <Components items={d.components} onOpen={onOpen} />}
      {d.fallback && d.fallback.length > 0 && <FallbackList fb={d.fallback} />}
      {d.links.filter((l) => l.url).length > 0 && (
        <section className="prov-sec">
          <h4>پیوندها</h4>
          <ul className="prov-links">
            {d.links
              .filter((l) => l.url)
              .map((l, i) => (
                <li key={i}>
                  <a href={l.url!} target="_blank" rel="noopener noreferrer">
                    {faText(l.label_fa)} ↗
                  </a>
                </li>
              ))}
          </ul>
        </section>
      )}
    </div>
  );
}

/** The IME settlement group the value does not include, for the same period: one line. */
function OtherGroupLine({ g, unit, onOpen }: { g: OtherGroup; unit: string; onOpen: () => void }) {
  return (
    <p className="note other-group">
      <span>
        گروه دیگر، «{faText(g.settlement_fa)}»: <span className="tnum">{provValue(g.price, unit)}</span>
        <span className="muted tnum">
          {' '}
          · {num(g.count)} معامله، {tons(g.qty_total)} تن
        </span>{' '}
        <span className="muted">(در عدد بالا نیامده است)</span>
      </span>{' '}
      {g.price != null && g.count > 0 && (
        <button type="button" className="btn small" onClick={onOpen} aria-label={`منبع گروه ${faText(g.settlement_fa)}`}>
          منبع این گروه <span aria-hidden="true">←</span>
        </button>
      )}
    </p>
  );
}

function FallbackList({ fb }: { fb: { product: string; source: string }[] }) {
  const names = useProductNames();
  return (
    <p className="note warn">
      قیمت از منبع دیگر: {fb.map((f) => `${names(f.product)} (${f.source})`).join('، ')}
    </p>
  );
}

function Components({ items, onOpen }: { items: ProvComponent[]; onOpen: (r: ProvRef, label: string) => void }) {
  return (
    <section className="prov-sec">
      <h4>اجزای محاسبه</h4>
      <ul className="prov-parts">
        {items.map((c, i) => (
          <li key={i}>
            <div className="part-main">
              <span className="part-label">{faText(c.label_fa)}</span>
              <span className="tnum part-value">{provValue(c.value, c.unit)}</span>
            </div>
            {c.detail && <EnergyDetail detail={c.detail} />}
            {c.ref ? (
              <button type="button" className="btn small" onClick={() => onOpen(c.ref!, faText(c.label_fa))} aria-label={`منبع ${faText(c.label_fa)}`}>
                منبع این عدد <span aria-hidden="true">←</span>
              </button>
            ) : (
              !c.detail && <span className="small muted">از ضرایب و تعرفه‌های ثبت‌شده</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function EnergyDetail({ detail }: { detail: Record<string, Num> }) {
  const d = detail;
  return (
    <div className="small muted">
      گاز: <span className="num">{num(d.gas_m3, 1)}</span> مترمکعب بر تن × <span className="num">{rial(d.gas_rial_per_m3)}</span> ریال · برق: <span className="num">{num(d.elec_kwh, 1)}</span> کیلووات‌ساعت بر تن × <span className="num">{rial(d.elec_rial_per_kwh)}</span> ریال
    </div>
  );
}

function Evidence({ ev }: { ev: Provenance['evidence'] }) {
  const e = ev as ProvEvidence;
  switch (e.type) {
    case 'ime_trades':
      return <ImeTrades e={e} />;
    case 'codal_letter':
      return <CodalLetter e={e} />;
    case 'fx_days':
      return <FxDays e={e} />;
    case 'manual':
      return <Manual e={e} />;
    case 'global_series':
      return <GlobalSeriesEv e={e} />;
    case 'import_file':
      // own-file import: the file, then the usual evidence (trades, days or letter) it carries
      return (
        <>
          <ImportFile e={e} />
          {e.source_type && e.source_type !== 'import_file' && <Evidence ev={{ ...e, type: e.source_type } as Provenance['evidence']} />}
        </>
      );
    case 'computed':
      return null;
    default:
      return <p className="note small">نوع شاهد: {String((ev as { type?: string }).type ?? '')}</p>;
  }
}

type Ev<K extends ProvEvidence['type']> = Extract<ProvEvidence, { type: K }>;

function ImeTrades({ e }: { e: Ev<'ime_trades'> }) {
  const withSettle = e.rows.some((r) => r.settlement !== undefined);
  const fromFile = e.rows.some((r) => r.file_name);
  const fileNames = [...new Set(e.rows.map((r) => r.file_name).filter((n): n is string => !!n))];
  return (
    <section className="prov-sec">
      <h4>معاملات به‌کاررفته</h4>
      <p className="small">
        <b>{num(e.count)}</b> معامله شاخص، جمعاً <span className="num">{tons(e.qty_total)}</span> تن
        {e.shown < e.count && <span className="muted"> · {num(e.shown)} معامله با بیشترین ارزش در جدول</span>}
      </p>
      {fileNames.length === 1 && (
        <p className="small muted">
          از فایل <span className="ltr">{fileNames[0]}</span>
        </p>
      )}
      <div className="table-wrap" tabIndex={0} role="region" aria-label="معاملات بورس کالا">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">تاریخ</th>
              <th scope="col">تولیدکننده</th>
              <th scope="col">نوع قرارداد</th>
              {withSettle && <th scope="col">نحوهٔ تسویه</th>}
              <th scope="col" className="n">تناژ</th>
              <th scope="col" className="n">قیمت (میلیون ریال/تن)</th>
              {fromFile && <th scope="col">ردیف فایل</th>}
            </tr>
          </thead>
          <tbody>
            {e.rows.map((r, i) => (
              <tr key={i}>
                <td className="ltr">{faDigits(r.date)}</td>
                <td>
                  <span className="wrap-cell narrow">{r.producer ?? DASH}</span>
                  {r.goods_name && <span className="small muted wrap-cell narrow">{r.goods_name}</span>}
                </td>
                <td>{r.contract_type ?? DASH}</td>
                {withSettle && <td>{r.settlement ? faText(r.settlement) : <span className="muted">نامشخص</span>}</td>}
                <td className="n">{tons(r.qty)}</td>
                <td className="n">{millionRial(r.price)}</td>
                {fromFile && (
                  <td className="small">
                    {r.file_name ? (
                      <>
                        {r.row_ref ? faDigits(r.row_ref) : DASH}
                        {fileNames.length > 1 && <span className="ltr wrap-any muted"> {r.file_name}</span>}
                      </>
                    ) : (
                      <span className="muted">سامانهٔ بورس</span>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function CodalLetter({ e }: { e: Ev<'codal_letter'> }) {
  const names = useProductNames();
  return (
    <section className="prov-sec">
      <h4>گزارش کدال</h4>
      <dl className="prov-meta">
        <dt>نامه</dt>
        <dd>
          {e.tracing_no ? <span className="num">{faDigits(e.tracing_no)}</span> : DASH}
          {e.is_amendment && <span className="badge warn" style={{ marginInlineStart: 6 }}>اصلاحیه</span>}
        </dd>
        <dt>عنوان</dt>
        <dd>{faText(e.title) || DASH}</dd>
        <dt>انتشار</dt>
        <dd className="ltr">{e.publish_dt ? faDigits(e.publish_dt) : DASH}</dd>
        <dt>پیوند</dt>
        <dd>
          {e.url ? (
            <a href={e.url} target="_blank" rel="noopener noreferrer">
              مشاهده در codal.ir ↗
            </a>
          ) : (
            DASH
          )}
        </dd>
      </dl>
      {e.rows.length > 0 && (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="ردیف‌های گزارش کدال">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">ردیف گزارش</th>
                <th scope="col">بازار</th>
                <th scope="col" className="n">فروش (تن)</th>
                <th scope="col" className="n">مبلغ (میلیون ریال)</th>
                <th scope="col" className="n">نرخ (میلیون ریال/تن)</th>
              </tr>
            </thead>
            <tbody>
              {e.rows.map((r, i) => (
                <tr key={i}>
                  <td>
                    <span className="wrap-cell narrow">{r.raw_name}</span>
                    {r.product && <span className="small muted">{names(r.product)}</span>}
                    {r.check_note && <span className="small down wrap-cell narrow">{faText(r.check_note)}</span>}
                  </td>
                  <td>{MARKET_LABEL[r.market] ?? r.market}</td>
                  <td className="n">{tons(r.sales_qty)}</td>
                  <td className="n">{num(r.amount)}</td>
                  <td className="n">{millionRial(r.rate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function FxDays({ e }: { e: Ev<'fx_days'> }) {
  return (
    <section className="prov-sec">
      <h4>نرخ روزها در TGJU ({num(e.rows.length)} روز)</h4>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="نرخ روزانه">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">روز</th>
              <th scope="col" className="n">نرخ پایانی (ریال)</th>
            </tr>
          </thead>
          <tbody>
            {e.rows.map((r) => (
              <tr key={r.date}>
                <td className="ltr">{faDigits(r.date)}</td>
                <td className="n">{rial(r.value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Manual({ e }: { e: Ev<'manual'> }) {
  return (
    <section className="prov-sec">
      <h4>قیمت‌های ثبت‌شده</h4>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="قیمت‌های ثبت‌شده">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">تاریخ</th>
              <th scope="col" className="n">قیمت ثبت‌شده</th>
              <th scope="col" className="n">به ریال، بدون ارزش افزوده</th>
              <th scope="col">محل</th>
              <th scope="col">یادداشت</th>
            </tr>
          </thead>
          <tbody>
            {e.rows.map((r, i) => (
              <tr key={i}>
                <td className="ltr">{faDigits(r.date)}</td>
                <td className="n">
                  {num(r.price ?? null, r.currency === 'USD' ? 1 : 0)} {CURRENCY_LABEL[r.currency ?? ''] ?? r.currency ?? ''}
                  {r.basis && <span className="small muted"> · {BASIS_LABEL[r.basis] ?? r.basis}</span>}
                </td>
                <td className="n">{millionRial(r.value)}</td>
                <td>{r.location ?? ''}</td>
                <td>
                  <span className="wrap-cell narrow">{r.note ?? ''}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {e.entries && e.entries.length > 0 && (
        <>
          <h4 style={{ marginTop: 10 }}>چه کسی، چه زمانی</h4>
          <ul className="prov-entries">
            {e.entries.map((a, i) => (
              <li key={i}>
                <b className="ltr">{a.username ?? DASH}</b> · {isoJ(a.at)} · <span className="ltr small muted">{a.action}</span>
                {a.detail && <div className="small muted wrap-any">{faText(a.detail)}</div>}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function GlobalSeriesEv({ e }: { e: Ev<'global_series'> }) {
  return (
    <section className="prov-sec">
      <h4>مقدارهای سری جهانی</h4>
      <dl className="prov-meta">
        <dt>سری</dt>
        <dd className="ltr">{e.series}</dd>
        <dt>ارزیابی</dt>
        <dd className="ltr">
          {e.provider} · {e.symbol} · {e.bate} · {e.unit}
        </dd>
        {e.attribution && (
          <>
            <dt>استناد</dt>
            <dd className="ltr">{e.attribution}</dd>
          </>
        )}
      </dl>
      {e.derived && <p className="note small">عدد ریالی مشتق است: مقدار منتشرشده ضرب در نرخ دلار آزاد.</p>}
      <div className="table-wrap" tabIndex={0} role="region" aria-label="مقدارهای سری جهانی">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">تاریخ</th>
              <th scope="col" className="n">مقدار</th>
              <th scope="col" className="n">نرخ دلار</th>
              <th scope="col" className="n">میلیون ریال</th>
              <th scope="col">فایل</th>
            </tr>
          </thead>
          <tbody>
            {e.rows.map((r, i) => (
              <tr key={i} className={r.used ? undefined : 'muted-row'}>
                <td className="ltr">
                  {faDigits(r.date)}
                  {!r.used && <span className="badge" style={{ marginInlineStart: 4 }}>کنار گذاشته</span>}
                  {r.corrected && <span className="badge warn" style={{ marginInlineStart: 4 }}>اصلاحی</span>}
                </td>
                <td className="n">{num(r.value, 2)}</td>
                <td className="n">{rial(r.fx_rate)}</td>
                <td className="n">{millionRial(r.rial)}</td>
                <td>
                  <span className="ltr small wrap-cell narrow">
                    {r.file_name ?? DASH}
                    {r.row_ref != null && ` · ${r.row_ref}`}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ImportFile({ e }: { e: Ev<'import_file'> }) {
  return (
    <section className="prov-sec">
      <h4>فایل واردشده</h4>
      <dl className="prov-meta">
        <dt>فایل</dt>
        <dd className="ltr">{e.file_name ?? DASH}</dd>
        {e.row_ref != null && (
          <>
            <dt>ردیف</dt>
            <dd className="ltr">{String(e.row_ref)}</dd>
          </>
        )}
        {e.row != null && (
          <>
            <dt>ردیف</dt>
            <dd className="num">{num(e.row)}</dd>
          </>
        )}
        {e.preset && (
          <>
            <dt>قالب</dt>
            <dd className="ltr">{e.preset}</dd>
          </>
        )}
        <dt>واردکننده</dt>
        <dd className="ltr">{e.imported_by ?? DASH}</dd>
        <dt>زمان ورود</dt>
        <dd>{isoJ(e.imported_at)}</dd>
        {e.sha256 && (
          <>
            <dt>SHA-256</dt>
            <dd className="ltr small" title={e.sha256}>
              {e.sha256.slice(0, 16)}…
            </dd>
          </>
        )}
        {e.evidence_file && (
          <>
            <dt>فایل شاهد</dt>
            <dd className="ltr">{e.evidence_file.name ?? DASH}</dd>
          </>
        )}
        {e.source_url && (
          <>
            <dt>نشانی منبع</dt>
            <dd>
              <a href={e.source_url} target="_blank" rel="noopener noreferrer" className="ltr">
                {e.source_url} ↗
              </a>
            </dd>
          </>
        )}
      </dl>
      {e.revisions && e.revisions.length > 1 && (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="نسخه‌های این مقدار">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">نسخه</th>
                <th scope="col" className="n">مقدار</th>
                <th scope="col">وضعیت</th>
                <th scope="col">ثبت</th>
              </tr>
            </thead>
            <tbody>
              {e.revisions.map((r, i) => (
                <tr key={i}>
                  <td className="num">{num(r.revision ?? i)}</td>
                  <td className="n">{num(r.value, 2)}</td>
                  <td>{REVISION_STATUS[r.status] ?? r.status}</td>
                  <td>
                    {isoJ(r.recorded_at)}
                    {r.decided_by && <span className="small muted ltr"> · {r.decided_by}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export const REVISION_STATUS: Record<string, string> = {
  current: 'جاری',
  accepted: 'پذیرفته',
  pending: 'در انتظار تصمیم',
  rejected: 'ردشده',
  superseded: 'جایگزین‌شده',
};
