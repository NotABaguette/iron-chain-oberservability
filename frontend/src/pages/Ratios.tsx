import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getRatioMatrix, getRatioPair, getRatiosRef } from '../api/client';
import type { Num, RatioBand, RatioMatrixResponse, RatiosRefResponse, Series } from '../api/types';
import { EChart } from '../charts/EChart';
import { lineOption } from '../charts/options';
import { luminance, mix, useChartTheme, type ChartTheme } from '../charts/theme';
import { GlobalControls, SelectField } from '../components/Controls';
import { DataTable } from '../components/DataTable';
import { Page } from '../components/Layout';
import { periodOptions, ProvButton, type ProvTarget } from '../components/Provenance';
import { Empty, Q } from '../components/States';
import { jDate, num, pct, pctFrac, ratioNum } from '../fa';
import { keep, useMeta, useMonths, useProductNames } from '../lib/meta';
import { useGlobalParams, useLocalParam } from '../lib/params';
import { addMonths } from '../lib/ym';

const TABS = [
  { key: 'ref', label: 'نسبت به شمش مرجع' },
  { key: 'matrix', label: 'ماتریس نسبت‌ها' },
  { key: 'pair', label: 'نسبت دو محصول' },
];

export default function Ratios() {
  const [tab, setTab] = useLocalParam('tab', 'ref');
  return (
    <Page title="نسبت‌ها">
      <div className="tabs" role="tablist" aria-label="نمای نسبت‌ها">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel">{tab === 'matrix' ? <MatrixTab /> : tab === 'pair' ? <PairTab /> : <RefTab />}</div>
    </Page>
  );
}

// ------------------------------------------------------------------ (a) vs reference billet
function RefTab() {
  const { params } = useGlobalParams();
  const q = useQuery({
    queryKey: ['ratios-ref', params.source, params.ref, params.from, params.to],
    queryFn: () => getRatiosRef({ source: params.source, ref: params.ref, from: params.from, to: params.to }),
    enabled: !!params.to,
    ...keep,
  });
  return (
    <>
      <GlobalControls show={['source', 'ref', 'range']} />
      <Q
        q={q}
        isEmpty={(d) => d.series.every((s) => s.data.every((v) => v == null))}
        empty={
          <div className="panel">
            <Empty title="نسبتی قابل محاسبه نیست" hint="نرخ شمش مرجع (کدال) یا قیمت محصولات در این منبع هنوز ثبت نشده است." to="/codal" toLabel="صفحه کدال" />
          </div>
        }
      >
        {(d) => <RefMultiples d={d} source={params.source} />}
      </Q>
    </>
  );
}

function bandMarks(bands: RatioBand[], x: string[], theme: ChartTheme) {
  if (!x.length) return { markArea: undefined, markLine: undefined };
  const first = x[0];
  const last = x[x.length - 1];
  const areas: unknown[] = [];
  const lines: unknown[] = [];
  for (const b of bands) {
    const from = b.from < first ? first : b.from;
    const to = b.to == null || b.to > last ? last : b.to;
    if (from > last || to < first || from > to) continue;
    const label = b.note ?? '';
    if (b.min_pct != null && b.max_pct != null) {
      areas.push([{ xAxis: from, yAxis: b.min_pct, name: label }, { xAxis: to, yAxis: b.max_pct }]);
    }
    for (const v of [b.min_pct, b.max_pct]) if (v != null) lines.push([{ coord: [from, v] }, { coord: [to, v] }]);
  }
  return {
    markArea: areas.length ? { silent: true, itemStyle: { color: theme.band }, label: { show: false }, data: areas } : undefined,
    markLine: lines.length
      ? { silent: true, symbol: 'none', lineStyle: { color: theme.bandLine, type: 'solid', width: 1.5 }, label: { show: false }, data: lines }
      : undefined,
  };
}

function RefMultiples({ d, source }: { d: RatiosRefResponse; source: string }) {
  const theme = useChartTheme();
  const idx = d.x.map((_, i) => i);
  const x = d.x;
  const series = d.series.filter((s) => s.data.some((v) => v != null));
  const empty = d.series.filter((s) => s.data.every((v) => v == null));
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>نسبت قیمت هر محصول به {d.ref.name_fa}</h2>
        <span className="unit">درصد · ناحیه/خط کم‌رنگ: نسبت رسمی نسبت به شمش در دوره اعتبار آن · ⚠ = بیرون از نسبت رسمی · مقیاس محور هر نمودار جداست</span>
      </div>
      <div className="multiples">
        {series.map((s) => (
          <RefMultiple key={s.key} s={s} idx={idx} x={x} bands={d.bands.filter((b) => b.product === s.key)} theme={theme} refCode={d.ref.code} refName={d.ref.name_fa} source={source} />
        ))}
      </div>
      {empty.length > 0 && (
        <p className="note">
          بدون داده در این بازه (قیمت محصول یا شمش مرجع ثبت نشده است): {empty.map((s) => s.name_fa).join('، ')}
        </p>
      )}
    </div>
  );
}

function RefMultiple({
  s,
  idx,
  x,
  bands: allBands,
  theme,
  refCode,
  refName,
  source,
}: {
  s: Series;
  idx: number[];
  x: string[];
  bands: RatioBand[];
  theme: ChartTheme;
  refCode: string;
  refName: string;
  source: string;
}) {
  const data = idx.map((i) => (s.data[i] == null ? null : s.data[i]! * 100));
  // Only bands set against billet are comparable with a ratio to the reference billet.
  const bands = allBands.filter((b) => b.ref_product === 'billet');
  const other = allBands.filter((b) => b.ref_product !== 'billet');
  const names = useProductNames();
  const outside = x.map((m, i) => {
    const v = data[i];
    if (v == null) return false;
    const b = bands.filter((b) => b.from <= m && (b.to == null || m <= b.to)).sort((a, c) => (a.from < c.from ? 1 : -1))[0];
    return !!b && ((b.max_pct != null && v > b.max_pct) || (b.min_pct != null && v < b.min_pct));
  });
  const nOutside = outside.filter(Boolean).length;
  const option = useMemo(() => {
    const marks = bandMarks(bands, x, theme);
    const vals = [...(data.filter((v) => v != null) as number[]), ...bands.flatMap((b) => [b.min_pct, b.max_pct]).filter((v): v is number => v != null)];
    const lo = Math.min(...vals);
    const hi = Math.max(...vals);
    const pad = (hi - lo) * 0.15 || hi * 0.05 || 1;
    return lineOption({
      theme,
      x,
      series: [{ key: s.key, name: s.name_fa, data, color: theme.series[0], ...marks }],
      yFormat: (v) => `${num(v, 0)}٪`,
      valueFormat: (v) => pct(v),
      yMin: Math.max(0, Math.floor(lo - pad)),
      yMax: Math.ceil(hi + pad),
    });
  }, [s, x, allBands, theme]); // eslint-disable-line react-hooks/exhaustive-deps
  const lastI = data.length - 1 - [...data].reverse().findIndex((v) => v != null);
  const prov: ProvTarget = {
    label: `نسبت ${s.name_fa} به ${refName}`,
    dims: [{ key: 'ym', label: 'ماه', options: periodOptions(x, s.data) }],
    build: (v) => (v.ym ? { kind: 'ratio', product: s.key, ref: refCode, source, ym: v.ym } : null),
  };
  return (
    <div className="multiple">
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'baseline' }}>
        <h3>{s.name_fa}</h3>
        <span className="small muted">
          آخرین: <span className={`num${outside[lastI] ? ' down' : ''}`}>{pct(data[lastI])}</span>
          {outside[lastI] && <span className="badge warn" style={{ marginInlineStart: 6 }}>⚠ بیرون از نسبت رسمی</span>}
        </span>
        <ProvButton target={prov} />
      </div>
      <EChart option={option} height={170} label={`نسبت ${s.name_fa} به شمش مرجع`} />
      {nOutside > 0 && (
        <div className="small down">
          ⚠ {num(nOutside)} ماه از {num(data.filter((v) => v != null).length)} ماه بیرون از نسبت رسمی
        </div>
      )}
      {other.map((b, i) => (
        <div key={`o${i}`} className="small muted">
          رسمی نسبت به {names(b.ref_product)} از {jDate(b.from)}
          {b.to ? ` تا ${jDate(b.to)}` : ''}: {b.min_pct != null ? `حداقل ${pct(b.min_pct)}` : ''}
          {b.max_pct != null ? ` حداکثر ${pct(b.max_pct)}` : ''} — با نسبت به شمش قابل مقایسه نیست و رسم نمی‌شود.
        </div>
      ))}
      {bands.map((b, i) => (
        <div key={i} className="small muted">
          رسمی از {jDate(b.from)}
          {b.to ? ` تا ${jDate(b.to)}` : ''}: {b.min_pct != null ? pct(b.min_pct) : ''}
          {b.min_pct != null && b.max_pct != null ? ' – ' : ''}
          {b.max_pct != null ? pct(b.max_pct) : ''}
          {b.note ? ` (${b.note})` : ''}
        </div>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ (b) cross-ratio matrix
function MatrixTab() {
  const { params } = useGlobalParams();
  const meta = useMeta();
  const months = useMonths();
  const defaultYm = meta.data ? addMonths(meta.data.months.max, -1) : '';
  const [ym, setYm] = useLocalParam('ym', defaultYm);
  const q = useQuery({
    queryKey: ['ratio-matrix', ym, params.source],
    queryFn: () => getRatioMatrix({ ym, source: params.source }),
    enabled: !!ym,
    ...keep,
  });
  return (
    <>
      <GlobalControls show={['source']}>
        <SelectField label="ماه" value={ym} options={[...months].reverse().map((m) => ({ value: m, label: jDate(m) }))} onChange={setYm} />
      </GlobalControls>
      <Q
        q={q}
        isEmpty={(d) => d.products.length === 0 || d.matrix.every((r) => r.every((v) => v == null))}
        empty={
          <div className="panel">
            <Empty title={`برای ${jDate(ym)} در این منبع قیمتی ثبت نشده است`} hint="ماه یا منبع دیگری انتخاب کنید." />
          </div>
        }
      >
        {(d) => <Matrix d={d} />}
      </Q>
    </>
  );
}

/** One «منبع» for the whole matrix: choose the row and the column in the panel. */
function matrixTarget(d: RatioMatrixResponse, source: string): ProvTarget | null {
  const rowOpts = d.products.filter((_, i) => d.matrix[i]?.some((v, j) => j !== i && v != null));
  if (!rowOpts.length) return null;
  return {
    label: `ماتریس نسبت‌ها — ${jDate(d.ym)}`,
    dims: [
      { key: 'a', label: 'سطر (صورت)', options: rowOpts.map((p) => ({ value: p.code, label: p.name_fa })) },
      {
        key: 'b',
        label: 'ستون (مخرج)',
        options: (v) => {
          const i = d.products.findIndex((p) => p.code === v.a);
          return d.products.filter((_, j) => j !== i && d.matrix[i]?.[j] != null).map((p) => ({ value: p.code, label: p.name_fa }));
        },
      },
    ],
    build: (v) => (v.a && v.b ? { kind: 'ratio', product: v.a, b: v.b, source, ym: d.ym } : null),
  };
}

function Matrix({ d }: { d: RatioMatrixResponse }) {
  const theme = useChartTheme();
  const { params, set } = useGlobalParams();
  const LIM = Math.log10(20);
  const cellColor = (v: Num) => {
    if (v == null || v <= 0) return { bg: 'transparent', fg: theme.text3 };
    const t = Math.max(-1, Math.min(1, Math.log10(v) / LIM));
    const bg = mix(theme.divMid, t < 0 ? theme.divNeg : theme.divPos, Math.abs(t) * 0.85);
    return { bg, fg: luminance(bg) < 0.33 ? '#ffffff' : '#191919' };
  };
  const open = (a: string, b: string) => {
    set({ tab: 'pair', a, b, source_a: params.source, source_b: params.source });
  };
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>ماتریس نسبت قیمت — {jDate(d.ym)}</h2>
        <span className="unit">هر خانه = قیمت محصول سطر ÷ قیمت محصول ستون · برای نمودار زمانی روی خانه بزنید</span>
        <span className="spacer" />
        <span className="legend-scale">
          <span className="ltr">۰٫۰۵</span>
          <span className="bar" style={{ background: `linear-gradient(to right, ${theme.divNeg}, ${theme.divMid}, ${theme.divPos})` }} />
          <span className="ltr">۲۰</span>
          <span>(مقیاس لگاریتمی، مرکز = ۱)</span>
        </span>
        <ProvButton target={matrixTarget(d, params.source)} />
      </div>
      <div className="table-wrap tall" tabIndex={0} role="region" aria-label="ماتریس نسبت‌ها">
        <table className="data heat">
          <thead>
            <tr>
              <th className="sticky-col" scope="col">
                سطر ÷ ستون
              </th>
              {d.products.map((p) => (
                <th key={p.code} scope="col" className="n">
                  {p.name_fa}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {d.products.map((row, i) => (
              <tr key={row.code}>
                <th scope="row" className="sticky-col" style={{ fontWeight: 500 }}>
                  {row.name_fa}
                </th>
                {d.products.map((col, j) => {
                  const v = d.matrix[i]?.[j] ?? null;
                  const c = cellColor(v);
                  return (
                    <td key={col.code} className="cell" style={{ background: c.bg, color: c.fg }}>
                      {i === j ? (
                        <span style={{ display: 'block', padding: '6px 8px', textAlign: 'left' }}>۱</span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => open(row.code, col.code)}
                          title={`${row.name_fa} ÷ ${col.name_fa}`}
                          aria-label={`${row.name_fa} تقسیم بر ${col.name_fa}: ${ratioNum(v)}`}
                        >
                          {ratioNum(v)}
                        </button>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ (c) any pair
function PairTab() {
  const meta = useMeta();
  const { params, set, search } = useGlobalParams();
  const a = search.get('a') ?? 'rebar';
  const b = search.get('b') ?? 'billet';
  const sa = search.get('source_a') ?? params.source;
  const sb = search.get('source_b') ?? params.source;
  const q = useQuery({
    queryKey: ['ratio-pair', a, b, sa, sb, params.from, params.to],
    queryFn: () => getRatioPair({ a, b, source_a: sa, source_b: sb, from: params.from, to: params.to }),
    enabled: !!params.to,
    ...keep,
  });
  const products = [...(meta.data?.products ?? [])].sort((x, y) => x.sort_order - y.sort_order).map((p) => ({ value: p.code, label: p.name_fa }));
  const sources = (meta.data?.sources ?? []).map((s) => ({ value: s.code, label: s.name_fa }));
  const theme = useChartTheme();
  return (
    <>
      <div className="controls">
        <SelectField label="صورت (محصول الف)" value={a} options={products} onChange={(v) => set({ a: v })} />
        <SelectField label="منبع الف" value={sa} options={sources} onChange={(v) => set({ source_a: v })} />
        <span style={{ alignSelf: 'center', fontSize: 18, color: 'var(--text-2)' }}>÷</span>
        <SelectField label="مخرج (محصول ب)" value={b} options={products} onChange={(v) => set({ b: v })} />
        <SelectField label="منبع ب" value={sb} options={sources} onChange={(v) => set({ source_b: v })} />
        <GlobalControls show={['range']} />
      </div>
      <Q
        q={q}
        isEmpty={(d) => d.series.every((s) => s.data.every((v) => v == null))}
        empty={
          <div className="panel">
            <Empty title="برای این دو محصول در منابع انتخاب‌شده ماه مشترکی با قیمت وجود ندارد" hint="منبع یا محصول دیگری انتخاب کنید." />
          </div>
        }
      >
        {(d) => {
          const idx = d.x.map((_, i) => i);
          const x = idx.map((i) => d.x[i]);
          const s = d.series[0];
          const data = idx.map((i) => (s.data[i] == null ? null : s.data[i]! * 100));
          const option = lineOption({
            theme,
            x,
            series: [{ key: 'ratio', name: s.name_fa, data, color: theme.series[0] }],
            yFormat: (v) => `${num(v, 0)}٪`,
            valueFormat: (v) => pct(v),
          });
          return (
            <>
              <div className="panel">
                <div className="panel-head">
                  <h2>{s.name_fa}</h2>
                  <span className="unit">درصد</span>
                  <span className="spacer" />
                  <ProvButton
                    target={{
                      label: s.name_fa,
                      dims: [{ key: 'ym', label: 'ماه', options: periodOptions(d.x, s.data) }],
                      build: (v) => (v.ym ? { kind: 'ratio', product: a, b, source: sa, source_b: sb, ym: v.ym } : null),
                    }}
                  />
                </div>
                <EChart option={option} height={320} label={`نمودار نسبت ${s.name_fa}`} />
              </div>
              <div className="panel">
                <DataTable
                  caption="جدول نسبت"
                  csvName={`ratio-${a}-${b}`}
                  rows={idx.map((i) => ({ x: d.x[i], v: s.data[i] })).reverse()}
                  rowKey={(r) => r.x}
                  columns={[
                    { key: 'x', label: 'ماه', render: (r) => jDate(r.x), csv: (r) => r.x },
                    { key: 'v', label: 'نسبت', numeric: true, render: (r) => pctFrac(r.v), csv: (r) => r.v },
                  ]}
                />
              </div>
            </>
          );
        }}
      </Q>
    </>
  );
}
