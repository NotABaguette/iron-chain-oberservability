// «قیمت‌های جهانی»: the fixed catalog of global series (GET /api/global/series), one series in
// detail (instruments, spec versions and breaks, values, chart), and for editors the import screen.
import { useMemo } from 'react';
import { Link, Navigate, Route, Routes, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { globalSeries, isMissingRoute } from '../api/client';
import type { GlobalInstrument, GlobalSeriesDetail, GlobalSeriesItem } from '../api/types';
import { EChart } from '../charts/EChart';
import { lineOption, type SeriesSpec } from '../charts/options';
import { useChartTheme } from '../charts/theme';
import { Legend } from '../components/ChartBits';
import { SelectField } from '../components/Controls';
import { HealthBadge } from '../components/Health';
import { Page } from '../components/Layout';
import { periodOptions, ProvButton, ServerUpdateNote } from '../components/Provenance';
import { Empty, ErrorState, Loading } from '../components/States';
import { DASH, faDigits, jDate, num } from '../fa';
import { useMe, useProductNames } from '../lib/meta';
import { useLocalParam } from '../lib/params';
import GlobalImport from './GlobalImport';

export const FREQ_LABEL: Record<string, string> = {
  daily: 'روزانه',
  twice_weekly: 'دو بار در هفته',
  weekly: 'هفتگی',
  fortnightly: 'دوهفتگی',
  dekad: 'دهه‌ای',
  monthly: 'ماهانه',
  quarterly: 'فصلی',
};
const CALC_LABEL: Record<string, string> = { assessment: 'ارزیابی', weekly_avg: 'میانگین هفتگی', monthly_avg: 'میانگین ماهانه' };
const BATE_LABEL: Record<string, string> = { c: 'پایانی (c)', h: 'بالا (h)', l: 'پایین (l)', mid: 'میانه (mid)', low: 'کمینه (low)', high: 'بیشینه (high)', settle: 'تسویه (settle)', value: 'مقدار (value)' };

export function instrumentLabel(i: GlobalInstrument): string {
  return `${i.provider_fa ?? i.provider} · ${i.symbol} · ${i.bate}`;
}

export default function Global() {
  const me = useMe();
  const editor = me.data?.role === 'editor';
  return (
    <Routes>
      <Route index element={<SeriesList editor={editor} />} />
      <Route path="series/:code" element={<SeriesDetailPage editor={editor} />} />
      <Route path="import" element={editor ? <GlobalImport /> : <Navigate to="/global" replace />} />
      <Route path="*" element={<Navigate to="/global" replace />} />
    </Routes>
  );
}

export function useSeriesList() {
  return useQuery({ queryKey: ['global-series'], queryFn: globalSeries.list, staleTime: 5 * 60_000 });
}

/** Series code → Persian name (the code itself until the list has loaded). */
export function useSeriesName(): (code: string | null | undefined) => string {
  const list = useSeriesList();
  return (code) => (code ? (list.data?.find((s) => s.code === code)?.name_fa ?? code) : DASH);
}

function MissingOrError({ error, retry }: { error: unknown; retry: () => void }) {
  if (isMissingRoute(error))
    return (
      <div className="panel">
        <ServerUpdateNote what="بخش قیمت‌های جهانی" />
      </div>
    );
  return <ErrorState error={error} retry={retry} />;
}

// ------------------------------------------------------------------ list
function SeriesList({ editor }: { editor: boolean }) {
  const q = useSeriesList();
  const names = useProductNames();
  return (
    <Page title="قیمت‌های جهانی" sub="شاخص‌های جهانی از فایل‌های خود مشترک یا منابع رسمی رایگان؛ هر عدد به فایل و ردیف خود برمی‌گردد">
      {editor && (
        <div className="controls">
          <Link className="btn primary" to="/global/import">
            بارگذاری فایل و بازبینی‌ها
          </Link>
        </div>
      )}
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <MissingOrError error={q.error} retry={() => q.refetch()} />
      ) : q.data.length === 0 ? (
        <div className="panel">
          <Empty title="فهرست سری‌های جهانی خالی است" hint="فهرست از seeds/global_series.yaml با دستور db seed ساخته می‌شود." />
        </div>
      ) : (
        <div className="panel">
          <div className="panel-head">
            <h2>سری‌ها</h2>
            <span className="unit">{num(q.data.length)} سری · «سری زنجیره» قیمت جهانی آن محصول را در نسبت‌ها و حاشیه‌ها می‌سازد</span>
          </div>
          <div className="table-wrap tall" tabIndex={0} role="region" aria-label="فهرست سری‌های جهانی">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">سری</th>
                  <th scope="col">محصول</th>
                  <th scope="col">ابزار اصلی</th>
                  <th scope="col" className="n">آخرین مقدار</th>
                  <th scope="col">تاریخ</th>
                  <th scope="col">وضعیت</th>
                </tr>
              </thead>
              <tbody>
                {q.data.map((s) => (
                  <SeriesRow key={s.code} s={s} product={s.product ? names(s.product) : null} />
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Page>
  );
}

function SeriesRow({ s, product }: { s: GlobalSeriesItem; product: string | null }) {
  const status = !s.latest ? 'empty' : s.stale ? 'warn' : 'ok';
  const label = !s.latest ? 'بدون مقدار' : s.stale ? 'کهنه' : 'به‌روز';
  const shown = s.latest ? s.instruments.find((i) => i.id === s.latest!.instrument) : null;
  return (
    <tr>
      <td style={{ whiteSpace: 'normal', minWidth: 220 }}>
        <Link to={`/global/series/${encodeURIComponent(s.code)}`} className="series-link">
          {s.name_fa}
        </Link>
        {s.name_en && <div className="small muted ltr">{s.name_en}</div>}
      </td>
      <td>
        {product ?? <span className="muted">—</span>}
        {s.chain && <div><span className="badge">سری زنجیره</span></div>}
      </td>
      <td className="small">
        {s.primary ? <span className="ltr">{instrumentLabel(s.primary)}</span> : DASH}
        <div className="muted">{num(s.instruments.length)} ابزار</div>
      </td>
      <td className="n">
        {s.latest ? (
          <>
            {num(s.latest.value, 2)} <span className="small muted">{s.latest.unit}</span>
            {shown && shown.id !== s.primary?.id && <div className="small muted">از {shown.symbol}</div>}
          </>
        ) : (
          DASH
        )}
      </td>
      <td>{s.latest ? jDate(s.latest.date) : DASH}</td>
      <td>
        <HealthBadge status={status} label={label} />
      </td>
    </tr>
  );
}

// ------------------------------------------------------------------ one series
function SeriesDetailPage({ editor }: { editor: boolean }) {
  const { code = '' } = useParams();
  const list = useSeriesList();
  const item = list.data?.find((s) => s.code === code);
  const [instParam, setInst] = useLocalParam('instrument', '');
  const instrument = instParam ? Number(instParam) : item?.primary?.id;
  const q = useQuery({
    queryKey: ['global-series', code, instrument ?? null],
    queryFn: () => globalSeries.detail(code, { instrument: instrument ?? undefined }),
    enabled: !!code && (list.isSuccess || list.isError),
  });
  const title = item?.name_fa ?? q.data?.name_fa ?? code;
  return (
    <Page title={title} sub={item?.name_en ?? q.data?.name_en ?? undefined}>
      <div className="controls">
        <Link className="btn small" to="/global">
          <span aria-hidden="true">→</span> همه سری‌ها
        </Link>
        {item && item.instruments.length > 1 && (
          <SelectField
            label="ابزار (ارزیابی)"
            value={String(instrument ?? '')}
            options={item.instruments.map((i) => ({ value: String(i.id), label: `${instrumentLabel(i)}${i.primary ? ' (اصلی)' : ''}${i.count ? ` — ${num(i.count)} مقدار` : ''}` }))}
            onChange={(v) => setInst(v === String(item.primary?.id) ? null : v)}
          />
        )}
        {editor && (
          <Link className="btn" to="/global/import">
            بارگذاری فایل
          </Link>
        )}
      </div>
      {list.isError && !q.isError && !isMissingRoute(list.error) && <p className="note warn">فهرست سری‌ها دریافت نشد؛ فقط ابزار اصلی نمایش داده می‌شود.</p>}
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <MissingOrError error={q.error} retry={() => q.refetch()} />
      ) : (
        <SeriesBody d={q.data} item={item} editor={editor} />
      )}
    </Page>
  );
}

function SeriesBody({ d, item, editor }: { d: GlobalSeriesDetail; item?: GlobalSeriesItem; editor: boolean }) {
  const names = useProductNames();
  const inst = d.instrument;
  const unit = d.unit ?? inst.unit ?? `${inst.currency}/${inst.uom ?? ''}`;
  return (
    <>
      <div className="grid-2">
        <div className="panel">
          <div className="panel-head">
            <h2>ابزار</h2>
            <span className="unit ltr">{inst.symbol}</span>
          </div>
          <dl className="kv">
            <dt>ارائه‌دهنده</dt>
            <dd>{inst.provider_fa ?? inst.provider}</dd>
            <dt>نماد و باته</dt>
            <dd>
              <span className="ltr">{inst.symbol}</span> · {BATE_LABEL[inst.bate] ?? inst.bate}
            </dd>
            <dt>نوع</dt>
            <dd>
              {CALC_LABEL[inst.calc_type] ?? inst.calc_type} · {FREQ_LABEL[inst.frequency ?? ''] ?? inst.frequency ?? 'نامعلوم'}
            </dd>
            <dt>واحد و مبنا</dt>
            <dd>
              <span className="ltr">{unit}</span>
              {inst.basis && (
                <>
                  {' · '}
                  <span className="ltr">{inst.basis}</span>
                </>
              )}
            </dd>
            {item?.product && (
              <>
                <dt>محصول زنجیره</dt>
                <dd>
                  {names(item.product)}
                  {item.chain && inst.primary && <span className="badge" style={{ marginInlineStart: 6 }}>قیمت «جهانی» زنجیره از این ابزار است</span>}
                </dd>
              </>
            )}
            {inst.description && (
              <>
                <dt>شرح</dt>
                <dd className="ltr">{inst.description}</dd>
              </>
            )}
            {inst.verify && inst.verify_note && (
              <>
                <dt>نیاز به تأیید</dt>
                <dd className="small ltr">{inst.verify_note}</dd>
              </>
            )}
            {(d.attribution ?? inst.attribution) && (
              <>
                <dt>استناد</dt>
                <dd className="small ltr">{d.attribution ?? inst.attribution}</dd>
              </>
            )}
          </dl>
        </div>
        <SpecPanel d={d} />
      </div>
      {d.x.length === 0 ? (
        <div className="panel">
          <Empty
            title="هنوز مقداری برای این ابزار وارد نشده است"
            hint={editor ? 'فایل خروجی حساب اشتراک (یا فایل رسمی رایگان) را در صفحهٔ بارگذاری وارد کنید.' : 'ویرایشگر باید فایل این شاخص را بارگذاری کند.'}
            to={editor ? '/global/import' : undefined}
            toLabel="بارگذاری فایل"
          />
        </div>
      ) : (
        <>
          <SeriesChart d={d} unit={unit} />
          <LatestValues d={d} unit={unit} />
        </>
      )}
    </>
  );
}

function SpecPanel({ d }: { d: GlobalSeriesDetail }) {
  const spec = d.instrument.spec;
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>مشخصات و تغییرهای آن</h2>
        <span className="unit">مقدارها از دو سوی یک تغییر مشخصات به هم وصل نمی‌شوند</span>
      </div>
      {spec ? (
        <dl className="kv">
          <dt>مشخصات جاری</dt>
          <dd className="ltr">{spec.text ?? DASH}</dd>
          {spec.effective_from_jalali && (
            <>
              <dt>از</dt>
              <dd>{jDate(spec.effective_from_jalali)}</dd>
            </>
          )}
          {(spec.fe_pct != null || spec.moisture_pct != null) && (
            <>
              <dt>عیار و رطوبت</dt>
              <dd>
                {spec.fe_pct != null && <>آهن {num(spec.fe_pct, 1)}٪ </>}
                {spec.moisture_pct != null && <>· رطوبت {num(spec.moisture_pct, 1)}٪</>}
              </dd>
            </>
          )}
          {spec.notice_url && (
            <>
              <dt>اطلاعیه</dt>
              <dd>
                <a href={spec.notice_url} target="_blank" rel="noopener noreferrer">
                  متن اطلاعیه ↗
                </a>
              </dd>
            </>
          )}
        </dl>
      ) : (
        <p className="muted small">مشخصاتی ثبت نشده است.</p>
      )}
      {d.breaks.length > 0 ? (
        <ol className="breaks">
          {d.breaks.map((b, i) => (
            <li key={i}>
              <b>{jDate(b.date)}</b>
              <div className="small ltr">
                {b.from_spec ?? DASH} <span aria-hidden="true">→</span> {b.to_spec ?? DASH}
              </div>
              {b.notice_url && (
                <a className="small" href={b.notice_url} target="_blank" rel="noopener noreferrer">
                  اطلاعیه ↗
                </a>
              )}
            </li>
          ))}
        </ol>
      ) : (
        <p className="small muted">تغییر مشخصاتی ثبت نشده است.</p>
      )}
    </div>
  );
}

/** One line per spec version: values across a break are never joined. */
function SeriesChart({ d, unit }: { d: GlobalSeriesDetail; unit: string }) {
  const theme = useChartTheme();
  const { x, segments } = useMemo(() => {
    const first = d.x[0];
    const last = d.x[d.x.length - 1];
    const cuts = d.breaks.map((b) => b.date).filter((b) => b > first && b <= last).sort();
    const xs = [...new Set([...d.x, ...cuts])].sort();
    const at = new Map(d.x.map((k, i) => [k, d.values[i]]));
    const bounds = [first, ...cuts];
    const segs = bounds.map((start, k) => {
      const end = cuts[k];
      return {
        start,
        end,
        data: xs.map((k2) => (k2 >= start && (end == null || k2 < end) ? (at.get(k2) ?? null) : null)),
      };
    });
    return { x: xs, segments: segs.filter((s) => s.data.some((v) => v != null)) };
  }, [d]);
  const n = segments.length;
  const series: SeriesSpec[] = segments.map((s, i) => ({
    key: `seg${i}`,
    name: n === 1 ? d.instrument.symbol : i === n - 1 ? `از ${faDigits(s.start)}` : `${faDigits(s.start)} تا پیش از ${faDigits(s.end ?? '')}`,
    data: s.data,
    color: i === n - 1 ? theme.series[0] : theme.series[1],
    dashed: i !== n - 1,
    markLine:
      i === n - 1 && d.breaks.length
        ? {
            silent: true,
            symbol: 'none',
            lineStyle: { color: theme.bandLine, type: 'dashed', width: 1.5 },
            label: { show: true, formatter: 'تغییر مشخصات', color: theme.text2, fontFamily: theme.font, fontSize: 11 },
            data: d.breaks.filter((b) => x.includes(b.date)).map((b) => ({ xAxis: b.date })),
          }
        : undefined,
  }));
  const option = useMemo(
    () =>
      lineOption({
        theme,
        x,
        series,
        yFormat: (v) => num(v, 0),
        valueFormat: (v) => `${num(v, 2)} ${unit}`,
        zoom: x.length > 60,
        connectNulls: false,
      }),
    [x, theme, unit, d], // eslint-disable-line react-hooks/exhaustive-deps
  );
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>روند</h2>
        <span className="unit ltr">{unit}</span>
        <span className="spacer" />
        <ProvButton
          target={{
            label: `${d.name_fa ?? d.code} (${d.instrument.symbol})`,
            dims: [{ key: 'day', label: 'روز', options: periodOptions(d.x) }],
            build: (v) => (v.day ? { kind: 'global', series: d.code, instrument: d.instrument.id, day: v.day } : null),
          }}
        />
      </div>
      <Legend items={series.map((s) => ({ key: s.key, name: s.name, color: s.color, dashed: s.dashed }))} />
      <EChart option={option} height={320} label={`نمودار ${d.name_fa ?? d.code}`} />
      {d.breaks.length > 0 && <p className="note">خط‌چین عمودی: تاریخ تغییر مشخصات. مقدارهای پیش از آن با خط‌چین و جدا رسم شده‌اند.</p>}
    </div>
  );
}

function LatestValues({ d, unit }: { d: GlobalSeriesDetail; unit: string }) {
  const corrected = new Set(d.corrected);
  const prelim = new Set(d.preliminary ?? []);
  const pending = new Set(d.pending ?? []);
  const rows = d.x.map((x, i) => ({ x, v: d.values[i] })).reverse().slice(0, 30);
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>آخرین مقدارها</h2>
        <span className="unit">
          {num(Math.min(30, d.x.length))} مقدار از {num(d.x.length)} · <span className="ltr">{unit}</span>
        </span>
      </div>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="آخرین مقدارها">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">تاریخ</th>
                  <th scope="col" className="n">مقدار</th>
                  <th scope="col">یادداشت</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.x}>
                    <td>{jDate(r.x)}</td>
                    <td className="n">{num(r.v, 2)}</td>
                    <td>
                      {corrected.has(r.x) && <span className="badge warn">اصلاحی ارائه‌دهنده</span>}
                      {prelim.has(r.x) && <span className="badge">مقدماتی</span>}
                      {pending.has(r.x) && <span className="badge warn">بازبینی در انتظار تصمیم</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
      </div>
    </div>
  );
}
