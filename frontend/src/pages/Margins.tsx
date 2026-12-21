import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { getMargins, getPrices } from '../api/client';
import type { MarginLinkSeries, MarginsResponse } from '../api/types';
import { EChart } from '../charts/EChart';
import { lineOption } from '../charts/options';
import { useChartTheme, type ChartTheme } from '../charts/theme';
import { Legend } from '../components/ChartBits';
import { GlobalControls } from '../components/Controls';
import { DataTable } from '../components/DataTable';
import { FallbackNote } from '../components/Fallback';
import { Page } from '../components/Layout';
import { periodOptions, ProvButton, type ProvTarget } from '../components/Provenance';
import { Empty, Q } from '../components/States';
import { jDate, METHOD_LABEL, money, moneyUnit, num, pct, ratioNum, toPlot } from '../fa';
import { keep, useMeta, useProductNames } from '../lib/meta';
import { useGlobalParams, useLocalParam } from '../lib/params';

const PARTS = [
  { key: 'spread', label: 'اختلاف قیمت' },
  { key: 'energy', label: 'هزینه انرژی' },
  { key: 'margin', label: 'حاشیه پس از انرژی' },
] as const;

export default function Margins() {
  const { params } = useGlobalParams();
  const q = useQuery({
    queryKey: ['margins', params.method, params.unit, params.source, params.from, params.to],
    queryFn: () => getMargins({ method: params.method, unit: params.unit, source: params.source, from: params.from, to: params.to }),
    enabled: !!params.to,
    ...keep,
  });
  return (
    <Page title="حاشیه سود" sub={`روش انرژی: ${METHOD_LABEL[params.method]}`}>
      <GlobalControls show={['unit', 'source', 'range', 'method']} />
      <Q
        q={q}
        isEmpty={(d) => d.x.length === 0 || d.links.every((l) => l.spread.every((v) => v == null))}
        empty={
          <div className="panel">
            <Empty
              title="حاشیه‌ای قابل محاسبه نیست"
              hint="قیمت ورودی‌ها/خروجی‌ها، ضرایب حلقه‌ها یا تعرفه انرژی ثبت نشده است. ضرایب و تعرفه‌ها را در «مدیریت داده» وارد کنید."
              to="/admin/links"
              toLabel="حلقه‌های زنجیره"
            />
          </div>
        }
      >
        {(d) => <MarginsBody d={d} source={params.source} from={params.from} to={params.to} />}
      </Q>
    </Page>
  );
}

function linkOption(l: MarginLinkSeries, x: string[], unit: string, theme: ChartTheme, endLabels: boolean) {
  return lineOption({
    theme,
    x,
    series: PARTS.map((p, i) => ({ key: p.key, name: p.label, data: l[p.key].map((v) => toPlot(v, unit)), color: theme.series[i] })),
    yFormat: (v) => num(v, 0),
    valueFormat: (v) => `${num(v, 1)} ${moneyUnit(unit)}`,
    endLabels,
    zeroBased: true,
  });
}

/** Why a link has no spread: the products of the link that have no price at all in this source and range. */
function useGapReasons(d: MarginsResponse, source: string, from?: string, to?: string) {
  const meta = useMeta();
  const names = useProductNames();
  const linkDefs = meta.data?.links ?? [];
  const needed = [...new Set(d.links.filter((l) => l.spread.every((v) => v == null)).flatMap((l) => {
    const def = linkDefs.find((x) => x.code === l.code);
    return def ? [def.output, ...def.inputs.map((i) => i.product)] : [];
  }))].sort();
  const q = useQuery({
    queryKey: ['prices', needed.join(','), source, 'rial', 'month', from, to],
    queryFn: () => getPrices({ products: needed, source, unit: 'rial', grain: 'month', from, to }),
    enabled: needed.length > 0 && !!to,
  });
  const empty = new Set((q.data?.series ?? []).filter((s) => s.data.every((v) => v == null)).map((s) => s.key));
  return (code: string): string => {
    const def = linkDefs.find((x) => x.code === code);
    const missing = def ? [def.output, ...def.inputs.map((i) => i.product)].filter((c) => empty.has(c)) : [];
    if (missing.length) return `قیمت ${missing.map(names).join(' و ')} در این منبع و بازه ثبت نشده است؛ اختلاف قیمت قابل محاسبه نیست.`;
    return 'ورودی‌ها و خروجی این حلقه در هیچ ماهی هم‌زمان قیمت ندارند.';
  };
}

/** «منبع» of one link: which of its three numbers, and which month. */
function marginTarget(l: MarginLinkSeries, d: MarginsResponse, source: string): ProvTarget | null {
  const parts = [...PARTS].reverse().filter((p) => l[p.key].some((v) => v != null));
  if (!parts.length) return null;
  return {
    label: `حلقهٔ ${l.name_fa}`,
    dims: [
      { key: 'metric', label: 'کدام عدد', options: parts.map((p) => ({ value: p.key, label: p.label })) },
      { key: 'ym', label: 'ماه', options: (v) => periodOptions(d.x, l[(v.metric || 'margin') as (typeof PARTS)[number]['key']]) },
    ],
    build: (v) => (v.ym ? { kind: 'margin', link: l.code, method: d.method, source, ym: v.ym, metric: v.metric } : null),
  };
}

function MarginsBody({ d, source, from, to }: { d: MarginsResponse; source: string; from?: string; to?: string }) {
  const theme = useChartTheme();
  const gapReason = useGapReasons(d, source, from, to);
  const energyGap = d.links.some((l) => l.spread.some((v, i) => v != null && l.energy[i] == null));
  const [sel, setSel] = useLocalParam('link', '');
  const selected = d.links.find((l) => l.code === sel) ?? d.links[0];
  const unit = d.unit;
  const legend = PARTS.map((p, i) => ({ key: p.key, name: p.label, color: theme.series[i] }));
  const big = useMemo(() => selected && linkOption(selected, d.x, unit, theme, true), [selected, d.x, unit, theme]);
  return (
    <>
      {d.caveats.length > 0 && (
        <div className="panel">
          <h3 style={{ marginBottom: 4 }}>یادداشت‌ها</h3>
          {d.caveats.map((c, i) => (
            <p key={i} className="note warn">
              {c}
            </p>
          ))}
          {energyGap && d.method === 'norm' && (
            <p className="note">
              ماه‌هایی که تعرفه گاز یا برق ندارند، هزینه انرژی و «حاشیه پس از انرژی» خالی نشان داده می‌شود (صفر نیست).{' '}
              <Link to="/admin/tariffs">ثبت تعرفه در مدیریت داده</Link>
            </p>
          )}
        </div>
      )}
      <div className="panel">
        <div className="panel-head">
          <h2>همه حلقه‌ها</h2>
          <span className="unit">{moneyUnit(unit)} · برای جزئیات روی نام حلقه بزنید</span>
        </div>
        <Legend items={legend} />
        <div className="multiples">
          {d.links.map((l) => (
            <SmallMultiple key={l.code} l={l} d={d} selected={l.code === selected?.code} onSelect={() => setSel(l.code)} gap={gapReason(l.code)} source={source} />
          ))}
        </div>
      </div>
      {selected && big && (
        <div className="panel">
          <div className="panel-head">
            <h2>{selected.name_fa}</h2>
            <span className="unit">{moneyUnit(unit)}</span>
            <span className="spacer" />
            <ProvButton target={marginTarget(selected, d, source)} />
          </div>
          <FallbackNote fb={selected.fallback} chosen={source} />
          <Legend items={legend} />
          <EChart option={big} height={320} label={`اختلاف قیمت، هزینه انرژی و حاشیه ${selected.name_fa}`} />
          <DataTable
            caption={`جدول حاشیه ${selected.name_fa}`}
            csvName={`margin-${selected.code}-${d.method}-${unit}`}
            rows={d.x.map((x, i) => ({ x, i })).reverse()}
            rowKey={(r) => r.x}
            columns={[
              { key: 'x', label: 'ماه', render: (r) => jDate(r.x), csv: (r) => r.x },
              ...PARTS.map((p) => ({
                key: p.key,
                label: p.label,
                numeric: true,
                render: (r: { i: number }) => <span className={p.key === 'margin' && (selected.margin[r.i] ?? 0) < 0 ? 'down' : undefined}>{money(selected[p.key][r.i], unit)}</span>,
                csv: (r: { i: number }) => selected[p.key][r.i],
                csvLabel: p.key,
              })),
              { key: 'pct', label: 'حاشیه ٪ قیمت خروجی', numeric: true, render: (r) => pct(selected.margin_pct[r.i]), csv: (r) => selected.margin_pct[r.i] },
            ]}
          />
        </div>
      )}
      {d.method === 'actual' && <Calibration d={d} />}
    </>
  );
}

function SmallMultiple({ l, d, selected, onSelect, gap, source }: { l: MarginLinkSeries; d: MarginsResponse; selected: boolean; onSelect: () => void; gap: string; source: string }) {
  const theme = useChartTheme();
  const option = useMemo(() => linkOption(l, d.x, d.unit, theme, false), [l, d.x, d.unit, theme]);
  const lastI = l.margin.length - 1 - [...l.margin].reverse().findIndex((v) => v != null);
  const noData = l.spread.every((v) => v == null);
  const withSpread = l.spread.filter((v) => v != null).length;
  const noEnergy = l.spread.filter((v, i) => v != null && l.energy[i] == null).length;
  return (
    <div className={`multiple${selected ? ' selected' : ''}`}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
        <button type="button" className="multiple-title" onClick={onSelect} aria-pressed={selected}>
          {l.name_fa}
        </button>
        {!noData && lastI >= 0 && lastI < l.margin.length && (
          <span className="small muted">
            آخرین حاشیه: <span className={`num ${(l.margin[lastI] ?? 0) < 0 ? 'down' : ''}`}>{money(l.margin[lastI], d.unit)}</span> ({pct(l.margin_pct[lastI])})
          </span>
        )}
        {!noData && <ProvButton target={marginTarget(l, d, source)} />}
      </div>
      {noData ? (
        <Empty title="اختلاف قیمت قابل محاسبه نیست" hint={gap} />
      ) : (
        <>
          <EChart option={option} height={160} label={`حاشیه ${l.name_fa}`} />
          <FallbackNote fb={l.fallback} chosen={source} />
          {noEnergy > 0 && (
            <p className="note small">
              هزینه انرژی {num(noEnergy)} ماه از {num(withSpread)} ماه در دسترس نیست{d.method === 'norm' ? ' (تعرفه ثبت نشده)' : ' (داده انرژی کدال نیست)'}؛ حاشیه آن ماه‌ها خالی است.
            </p>
          )}
        </>
      )}
    </div>
  );
}

function Calibration({ d }: { d: MarginsResponse }) {
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>ضریب کالیبراسیون شرکت‌های یکپارچه</h2>
        <span className="unit">هزینه واقعی انرژی ÷ هزینه بر پایه نُرم · ردیف‌های خارج از ۰٫۷ تا ۱٫۴ علامت خورده‌اند</span>
      </div>
      {d.calibration.length === 0 ? (
        <Empty title="ضریبی محاسبه نشده است" hint="گزارش انرژی کدال برای شرکت‌های یکپارچه هنوز خوانده نشده است." to="/codal" toLabel="صفحه کدال" />
      ) : (
        <DataTable
          caption="ضریب کالیبراسیون"
          csvName="calibration"
          rows={d.calibration}
          rowKey={(r) => `${r.ticker}-${r.ym}`}
          rowClass={(r) => (r.flag ? 'flag' : undefined)}
          columns={[
            { key: 't', label: 'نماد', render: (r) => r.ticker, csv: (r) => r.ticker },
            { key: 'n', label: 'شرکت', render: (r) => r.name_fa, csv: (r) => r.name_fa },
            { key: 'ym', label: 'ماه', render: (r) => jDate(r.ym), csv: (r) => r.ym },
            { key: 'k', label: 'ضریب', numeric: true, render: (r) => ratioNum(r.k), csv: (r) => r.k },
            { key: 'f', label: 'وضعیت', render: (r) => (r.flag ? <span className="badge warn">⚠ خارج از بازه</span> : <span className="badge good">✓ در بازه</span>), csv: (r) => (r.flag ? 'flag' : '') },
          ]}
        />
      )}
    </div>
  );
}
