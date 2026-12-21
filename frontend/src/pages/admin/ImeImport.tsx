// The IME trade-report import, told simply: one sentence first, then a line per product, then the
// days already stored (compared, never replaced), the rows outside the chain folded away, and the
// first rows of the file.
import type { DataImportResult, ImeCompareDay, ImeCompareRow } from '../../api/types';
import { StatChips } from '../../components/Health';
import { DASH, faDigits, faText, millionRial, num, tons } from '../../fa';
import { useProductNames } from '../../lib/meta';

/** IME category groups the import works in. */
export const IME_GROUP_FA: Record<string, string> = { '1-1': 'فولاد', '1-49': 'سنگ آهن', '1-97': 'آهن اسفنجی' };
const ORIGIN_FA: Record<string, string> = { api: 'سامانهٔ بورس کالا', file: 'فایلی دیگر' };
const ROW_STATUS: Record<string, [string, string]> = {
  new: ['good', 'جدید'],
  equal: ['', 'برابر'],
  different: ['warn', 'متفاوت'],
  only_in_file: ['warn', 'فقط در فایل'],
};
const FIELD_FA: Record<string, string> = { symbol: 'نماد', contract_type: 'نوع قرارداد', qty: 'تناژ', price_avg: 'قیمت', offered: 'عرضه' };

const groupFa = (g: string) => (IME_GROUP_FA[g] ? `${IME_GROUP_FA[g]} (${faDigits(g)})` : faDigits(g));

/** Whether a dry-run answer is the IME trade-report kind (newer servers). */
export function isImeReport(r: DataImportResult): boolean {
  return r.chain_rows != null || r.days != null || r.outside_chain != null;
}

/** «۳۴ ردیف زنجیره وارد می‌شود، ۴۷ ردیف خارج از زنجیره کنار گذاشته می‌شود». */
export function imeLead(r: DataImportResult, applied: boolean): string {
  const days = r.days ?? [];
  const insert = days.filter((d) => d.action === 'insert').reduce((a, d) => a + d.rows, 0);
  const compare = days.filter((d) => d.action === 'compare').reduce((a, d) => a + d.rows, 0);
  const outside = (r.outside_chain ?? []).reduce((a, o) => a + o.rows, 0);
  const parts: string[] = [];
  if (insert || !compare) parts.push(`${num(days.length ? insert : (r.chain_rows ?? r.inserted))} ردیف زنجیره ${applied ? 'وارد شد' : 'وارد می‌شود'}`);
  if (compare) parts.push(`${num(compare)} ردیف فقط با داده‌های ذخیره‌شده مقایسه ${applied ? 'شد' : 'می‌شود'}`);
  if (outside) parts.push(`${num(outside)} ردیف خارج از زنجیره کنار گذاشته ${applied ? 'شد' : 'می‌شود'}`);
  return parts.join('، ');
}

export function ImePreview({ r }: { r: DataImportResult }) {
  const names = useProductNames();
  const products = Object.entries(r.products ?? {}).sort((a, b) => b[1].rows - a[1].rows);
  const outside = r.outside_chain ?? [];
  const outsideRows = outside.reduce((a, o) => a + o.rows, 0);
  const days = r.days ?? [];
  const rows = r.preview.slice(0, 20);
  const errors = r.errors_total ?? r.errors.length;
  return (
    <div className="import-preview ime-preview">
      <p className="lead-line">{imeLead(r, false)}.</p>

      {products.length > 0 && (
        <section aria-labelledby="ime-products">
          <h3 className="sub-title" id="ime-products">
            هر محصول
          </h3>
          <ul className="product-lines">
            {products.map(([code, p]) => (
              <li key={code}>
                <b>{names(code)}</b>: {num(p.rows)} ردیف
                {p.benchmark_trades > 0 ? (
                  <span className="muted">
                    {' '}
                    · {num(p.benchmark_trades)} معاملهٔ شاخص، {tons(p.benchmark_tons)} تن
                  </span>
                ) : (
                  <span className="muted"> · معاملهٔ شاخص ندارد</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {days.length > 0 && (
        <section aria-labelledby="ime-days">
          <h3 className="sub-title" id="ime-days">
            روزها
          </h3>
          <ul className="day-lines">
            {days.map((d) => (
              <li key={`${d.date}-${d.group}`}>
                <span className={`badge ${d.action === 'insert' ? 'good' : 'warn'}`}>{d.action === 'insert' ? 'ورود' : 'فقط مقایسه'}</span> {faDigits(d.date)} · {groupFa(d.group)}:{' '}
                {num(d.rows)} ردیف
                {d.action === 'compare' && <span className="muted"> · پیش‌تر از {ORIGIN_FA[d.origin ?? ''] ?? d.origin} ذخیره شده</span>}
              </li>
            ))}
          </ul>
          {days.some((d) => d.action === 'compare') && (
            <p className="note small">
              برای روزی که داده دارد چیزی وارد یا جایگزین نمی‌شود؛ فایل فقط با داده‌های ذخیره‌شده مقایسه می‌شود و نتیجه در گزارش رویدادها می‌ماند. برای وارد کردن فایل دیگری برای چنین روزی، نخست «پشتیبان و پاک کردن» بورس کالا.
            </p>
          )}
        </section>
      )}

      {(r.compare ?? []).map((c) => (
        <CompareDay key={`${c.date}-${c.group}`} c={c} />
      ))}

      {outside.length > 0 && (
        <details className="fold">
          <summary>
            {num(outsideRows)} ردیف خارج از زنجیره ({num(outside.length)} کالا) — وارد نمی‌شود
          </summary>
          <ul className="fold-list">
            {outside.map((o) => (
              <li key={o.goods_name}>
                {faText(o.goods_name)} <span className="muted">· {num(o.rows)} ردیف</span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {errors > 0 && (
        <div className="errors-box" role="alert">
          <b>{num(errors)} ردیف خطا دارد و ذخیره نمی‌شود:</b>
          <ul className="problems">
            {r.errors.slice(0, 50).map((e, i) => (
              <li key={i}>
                {e.row != null && <span className="mchip">ردیف {faDigits(e.row)}</span>} {faText(e.message_fa)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {(r.warnings ?? []).length > 0 && (
        <details className="fold">
          <summary>یادداشت‌های سرور ({num(r.warnings!.length)})</summary>
          <ul className="fold-list">
            {r.warnings!.map((w, i) => (
              <li key={i}>{faText(w)}</li>
            ))}
          </ul>
        </details>
      )}

      {rows.length > 0 && (
        <details className="fold">
          <summary>{num(rows.length)} ردیف نخست فایل</summary>
          <div className="table-wrap" tabIndex={0} role="region" aria-label="ردیف‌های نخست فایل">
            <table className="data compact">
              <thead>
                <tr>
                  <th scope="col" className="n">
                    ردیف
                  </th>
                  <th scope="col">محصول</th>
                  <th scope="col">کالا و تولیدکننده</th>
                  <th scope="col">نوع قرارداد</th>
                  <th scope="col" className="n">
                    تناژ
                  </th>
                  <th scope="col" className="n">
                    قیمت (میلیون ریال/تن)
                  </th>
                  <th scope="col">شاخص</th>
                  <th scope="col">وضعیت</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((x, i) => {
                  const st = ROW_STATUS[String(x.status)] ?? ['', String(x.status ?? DASH)];
                  return (
                    <tr key={i}>
                      <td className="n">{num(x.row as number)}</td>
                      <td>{x.product ? names(String(x.product)) : DASH}</td>
                      <td>
                        <span className="wrap-cell narrow">{faText(String(x.goods_name ?? DASH))}</span>
                        <span className="small muted wrap-cell narrow">{faText(String(x.producer ?? ''))}</span>
                      </td>
                      <td>{faText(String(x.contract_type ?? DASH))}</td>
                      <td className="n">{tons(x.qty as number)}</td>
                      <td className="n">{millionRial(x.price_avg as number)}</td>
                      <td>{x.is_benchmark ? 'بله' : 'خیر'}</td>
                      <td>{st[0] ? <span className={`badge ${st[0]}`}>{st[1]}</span> : st[1]}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}

function CompareDay({ c }: { c: ImeCompareDay }) {
  return (
    <section className="compare-day" aria-label={`مقایسهٔ ${faDigits(c.date)} ${groupFa(c.group)}`}>
      <h3 className="sub-title">
        مقایسه با داده‌های ذخیره‌شده: {faDigits(c.date)} · {groupFa(c.group)}
      </h3>
      <p className="small muted">
        {num(c.file_rows)} ردیف در فایل، {num(c.db_rows)} ردیف ذخیره‌شده از {ORIGIN_FA[c.origin] ?? c.origin}
      </p>
      <StatChips
        items={[
          { label: 'برابر', value: c.equal, cls: 'good' },
          { label: 'متفاوت', value: c.different.length, cls: c.different.length ? 'warn' : '' },
          { label: 'فقط در فایل', value: c.only_in_file.length, cls: c.only_in_file.length ? 'warn' : '' },
          { label: 'فقط در پایگاه داده', value: c.only_in_db.length, cls: c.only_in_db.length ? 'warn' : '' },
        ]}
      />
      {c.different.length > 0 && (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="ردیف‌های متفاوت">
          <table className="data compact">
            <caption className="sub-title">ردیف‌های متفاوت</caption>
            <thead>
              <tr>
                <th scope="col" className="n">
                  ردیف فایل
                </th>
                <th scope="col">کالا و تولیدکننده</th>
                <th scope="col">تفاوت</th>
                <th scope="col">در فایل</th>
                <th scope="col">ذخیره‌شده</th>
              </tr>
            </thead>
            <tbody>
              {c.different.map((d, i) => (
                <tr key={i}>
                  <td className="n">{d.file.row != null ? num(d.file.row) : DASH}</td>
                  <td>
                    <span className="wrap-cell narrow">{faText(d.file.goods_name ?? d.file.symbol ?? DASH)}</span>
                    <span className="small muted wrap-cell narrow">{faText(d.file.producer ?? '')}</span>
                  </td>
                  <td>{d.fields.map((f) => FIELD_FA[f] ?? f).join('، ')}</td>
                  <td className="tnum">{d.fields.map((f) => fieldValue(d.file, f)).join(' · ')}</td>
                  <td className="tnum">{d.fields.map((f) => fieldValue(d.db, f)).join(' · ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <OnlyList title="فقط در فایل" rows={c.only_in_file} />
      <OnlyList title="فقط در پایگاه داده" rows={c.only_in_db} />
    </section>
  );
}

function fieldValue(r: ImeCompareRow, f: string): string {
  const v = (r as unknown as Record<string, unknown>)[f];
  if (v == null || v === '') return DASH;
  if (f === 'price_avg') return `${millionRial(v as number)} میلیون ریال/تن`;
  if (f === 'qty' || f === 'offered') return `${tons(v as number)} تن`;
  return faText(String(v));
}

function OnlyList({ title, rows }: { title: string; rows: ImeCompareRow[] }) {
  if (!rows.length) return null;
  return (
    <details className="fold">
      <summary>
        {title}: {num(rows.length)} ردیف
      </summary>
      <ul className="fold-list">
        {rows.map((x, i) => (
          <li key={i}>
            {x.row != null && <span className="mchip">ردیف {faDigits(x.row)}</span>} {faText(x.goods_name ?? x.symbol ?? DASH)} · {faText(x.producer ?? '')} · {faText(x.contract_type ?? '')} ·{' '}
            <span className="tnum">
              {tons(x.qty)} تن، {millionRial(x.price_avg)} میلیون ریال/تن
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}
