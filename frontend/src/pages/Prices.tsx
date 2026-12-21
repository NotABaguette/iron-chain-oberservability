import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getPrices } from '../api/client';
import type { Grain, PriceSeries, PriceSeriesResponse } from '../api/types';
import { EChart } from '../charts/EChart';
import { lineOption } from '../charts/options';
import { useChartTheme, useStableSlots } from '../charts/theme';
import { ProductChips, Legend } from '../components/ChartBits';
import { GlobalControls, ScaleControl, Segmented, spanMonths, useScale, type ScaleMode } from '../components/Controls';
import { DataTable } from '../components/DataTable';
import { Page } from '../components/Layout';
import { periodOptions, periodParam, ProvButton, type ProvTarget } from '../components/Provenance';
import { Empty, Q } from '../components/States';
import { faText, GRAIN_LABEL, jDate, jShort, money, moneyUnit, num, toPlot, tons } from '../fa';
import { keep, useMeta } from '../lib/meta';
import { useGlobalParams, useLocalParam } from '../lib/params';

export default function Prices() {
  const meta = useMeta();
  const { params } = useGlobalParams();
  const [productsParam, setProducts] = useLocalParam('products', 'billet,rebar,hrc');
  const [grain, setGrain] = useLocalParam('grain', 'month');
  const [settle, setSettle] = useLocalParam('settlement', 'headline');
  const split = params.source === 'ime' && settle === 'split';
  const selected = productsParam.split(',').filter(Boolean);
  const theme = useChartTheme();
  const slots = useStableSlots(selected);
  const colors = Object.fromEntries(selected.map((c) => [c, theme.series[slots[c] % 8]]));

  const q = useQuery({
    queryKey: ['prices', selected.join(','), params.source, params.unit, grain, params.from, params.to, split],
    queryFn: () =>
      getPrices({ products: selected, source: params.source, unit: params.unit, grain: grain as Grain, from: params.from, to: params.to, settlement: split ? 'split' : undefined }),
    enabled: selected.length > 0 && !!params.to,
    ...keep,
  });
  const [scale, setScale] = useScale(params.unit === 'rial' && spanMonths(params.from, params.to) > 60);
  const sourceName = meta.data?.sources.find((s) => s.code === params.source)?.name_fa ?? params.source;
  const products = [...(meta.data?.products ?? [])].sort((a, b) => a.sort_order - b.sort_order);
  // Offered only when the server tells the IME settlement group of its lines (older servers do not).
  const hasGroups = params.source === 'ime' && (split || !!q.data?.series.some((s) => s.settlement != null));

  return (
    <Page title="قیمت‌ها" sub={`منبع: ${sourceName}`}>
      <GlobalControls show={['unit', 'source', 'range']}>
        <Segmented
          label="دانه‌بندی زمانی"
          value={grain}
          options={[
            { value: 'month', label: GRAIN_LABEL.month },
            { value: 'day', label: GRAIN_LABEL.day },
          ]}
          onChange={setGrain}
        />
        <ScaleControl value={scale} onChange={setScale} />
        {hasGroups && (
          <Segmented
            label="تفکیک نحوهٔ پرداخت"
            value={split ? 'split' : 'headline'}
            options={[
              { value: 'headline', label: 'گروه اصلی هر محصول' },
              { value: 'split', label: 'نقدی و اعتباری جدا' },
            ]}
            onChange={setSettle}
          />
        )}
        <ProductChips products={products} selected={selected} onChange={(c) => setProducts(c.join(','))} colors={colors} />
      </GlobalControls>
      {selected.length === 0 ? (
        <div className="panel">
          <Empty title="محصولی انتخاب نشده است" hint="از فهرست بالا یک یا چند محصول انتخاب کنید." />
        </div>
      ) : (
        <Q
          q={q}
          isEmpty={(d) => d.x.length === 0 || d.series.every((s) => s.data.every((v) => v == null))}
          empty={
            <div className="panel">
              <Empty
                title={`برای محصولات انتخاب‌شده در «${sourceName}» داده‌ای در این بازه نیست`}
                hint={
                  params.source === 'bazaar' || params.source === 'global'
                    ? 'قیمت‌های بازار آزاد و جهانی از «مدیریت داده › قیمت‌های دستی» وارد می‌شوند.'
                    : 'بازه زمانی یا منبع را تغییر دهید، یا وضعیت جمع‌آورها را بررسی کنید.'
                }
                to={params.source === 'bazaar' || params.source === 'global' ? '/admin/prices' : '/admin/runs'}
              />
            </div>
          }
        >
          {(d) => <PricesBody d={d} colors={colors} sourceName={sourceName} scale={scale} source={params.source} split={split} />}
        </Q>
      )}
    </Page>
  );
}

/** «منبع» for the price chart: choose the product and the month (or day) in the panel. */
function pricesTarget(d: PriceSeriesResponse, source: string, split: boolean): ProvTarget | null {
  const withData = d.series.filter((s) => s.data.some((v) => v != null));
  if (!withData.length) return null;
  return {
    label: 'قیمت‌های نمودار',
    dims: [
      { key: 'product', label: split ? 'محصول و گروه' : 'محصول', options: withData.map((s) => ({ value: s.key, label: seriesName(s) })) },
      {
        key: 'period',
        label: d.grain === 'month' ? 'ماه' : 'روز',
        options: (v) => periodOptions(d.x, withData.find((s) => s.key === v.product)?.data),
      },
    ],
    build: (v) => {
      if (!v.product || !v.period) return null;
      const s = withData.find((x) => x.key === v.product);
      // split lines are «billet:cash»: the product and its settlement group
      const settlement = split && s?.settlement ? { settlement: String(s.settlement) } : {};
      return { kind: 'price', product: productOf(v.product), source, ...settlement, ...periodParam(v.period) };
    },
  };
}

/** «billet:cash» → «billet». */
const productOf = (key: string) => key.split(':')[0];
/** Product name with its IME settlement group, when the server tells it. */
function seriesName(s: PriceSeries): string {
  if (!s.settlement_fa || s.name_fa.includes(s.settlement_fa)) return s.name_fa;
  return `${s.name_fa} · ${s.settlement_fa}`;
}
/** Line style per settlement group, so colour is never the only cue: cash solid, credit dashed, unknown dotted. */
function lineStyle(s: PriceSeries): { dashed?: boolean; dotted?: boolean } {
  if (s.settlement === 'credit') return { dashed: true };
  if (s.settlement === 'unknown') return { dotted: true };
  return {};
}
const STYLE_FA: Record<string, string> = { cash: 'خط پیوسته', credit: 'خط‌چین', unknown: 'نقطه‌چین' };

function PricesBody({
  d: raw,
  colors,
  sourceName,
  scale,
  source,
  split,
}: {
  d: PriceSeriesResponse;
  colors: Record<string, string>;
  sourceName: string;
  scale: ScaleMode;
  source: string;
  split: boolean;
}) {
  const theme = useChartTheme();
  const unit = raw.unit;
  const grouped = raw.series.some((s) => s.settlement != null);
  // In the split view a group without any lot in the range is left out (its product is still named below if nothing traded).
  const d = useMemo(() => (split && grouped ? { ...raw, series: raw.series.filter((s) => s.data.some((v) => v != null)) } : raw), [raw, split, grouped]);
  const colorOf = (s: PriceSeries) => colors[productOf(s.key)] ?? theme.series[0];
  const breaks = useMemo(
    () =>
      (raw.breaks ?? [])
        .map((b) => ({ ...b, at: raw.x.find((x) => x >= b.x) }))
        .filter((b): b is typeof b & { at: string } => !!b.at && b.at !== raw.x[0]),
    [raw],
  );
  const option = useMemo(
    () =>
      lineOption({
        theme,
        x: d.x,
        series: d.series.map((s, i) => ({
          key: s.key,
          name: seriesName(s),
          endName: s.name_fa,
          data: s.data.map((v) => toPlot(v, unit)),
          color: colorOf(s),
          ...lineStyle(s),
          markLine:
            i === 0 && breaks.length
              ? {
                  silent: true,
                  symbol: 'none',
                  lineStyle: { color: theme.text2, type: [2, 3], width: 1 },
                  label: { show: false },
                  data: breaks.map((b) => ({ xAxis: b.at })),
                }
              : undefined,
        })),
        yFormat: (v) => num(v, 0),
        valueFormat: (v) => `${num(v, 1)} ${moneyUnit(unit)}`,
        endLabels: !split,
        zoom: d.grain === 'day' || d.x.length > 72,
        logScale: scale === 'log',
        connectNulls: d.grain === 'day',
      }),
    [d, theme, colors, unit, scale, breaks, split],
  );
  const rows = d.x.map((x, i) => ({ x, i }));
  const missing = split && grouped ? [...new Set(raw.series.map((s) => productOf(s.key)))].filter((k) => !d.series.some((s) => productOf(s.key) === k)).map((k) => raw.series.find((s) => productOf(s.key) === k)!) : d.series.filter((s) => s.data.every((v) => v == null));
  // series whose data stops well before the end of the range (e.g. scrap after 1393)
  const lastX = d.x[d.x.length - 1];
  // «نامشخص» lines end where labelled history begins; that is not stale data
  const stale = d.series
    .filter((s) => s.settlement !== 'unknown')
    .map((s) => ({ s, i: lastIndexOf(s.data) }))
    .filter(({ i }) => i >= 0 && (d.grain === 'month' ? d.x.length - 1 - i >= 6 : d.x[i].slice(0, 7) < lastX.slice(0, 7)));
  const hasVolume = d.series.some((s) => s.volume?.some((v) => v != null));
  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <h2>روند قیمت</h2>
          <span className="unit">{moneyUnit(unit)} · {sourceName}</span>
          <span className="spacer" />
          <ProvButton target={pricesTarget(d, source, split && grouped)} />
        </div>
        <Legend
          always={grouped}
          items={d.series.map((s) => ({ key: s.key, name: grouped && s.settlement ? `${seriesName(s)} (${STYLE_FA[String(s.settlement)] ?? ''})` : seriesName(s), color: colorOf(s), ...lineStyle(s) }))}
        />
        <EChart option={option} height={360} label={`نمودار قیمت ${d.series.map(seriesName).join('، ')}`} />
        {grouped && (
          <p className="note">
            {split
              ? 'هر محصول تا سه خط دارد: پرداخت نقدی (خط پیوسته)، با امکان پرداخت اعتباری (خط‌چین) و معاملات قدیمی بدون برچسب «نامشخص» (نقطه‌چین). این گروه‌ها هیچ‌گاه با هم میانگین گرفته نمی‌شوند.'
              : 'هر خط فقط گروه اصلی همان محصول است (نامش کنار هر خط در راهنمای بالا آمده). معاملاتی که امکان پرداخت اعتباری دارند گران‌ترند و با معاملات نقدی میانگین گرفته نمی‌شوند؛ برای دیدن هر دو، «تفکیک نحوهٔ پرداخت» را بزنید.'}
          </p>
        )}
        {breaks.length > 0 && (
          <p className="note breaks-note">
            {breaks.map((b) => `${d.grain === 'month' ? jDate(b.at) : jShort(b.at)}: ${faText(b.reason_fa)}`).join(' · ')} (خط عمودی نقطه‌چین در نمودار)
          </p>
        )}
        {missing.length > 0 && (
          <p className="note warn">
            در این بازه و منبع قیمتی ثبت نشده است: {missing.map((s) => (split ? s.name_fa : seriesName(s))).join('، ')}
            {missing.length < d.series.length ? ' (این سری‌ها در نمودار خالی‌اند، نه صفر).' : '.'}
          </p>
        )}
        {stale.length > 0 && (
          <p className="note">
            {stale.map(({ s, i }) => `آخرین قیمت ${seriesName(s)}: ${d.grain === 'month' ? jDate(d.x[i]) : jShort(d.x[i])}`).join(' · ')} — پس از آن داده‌ای در این منبع نیست.
          </p>
        )}
        {d.grain === 'day' && <p className="note">روزانه: هر نقطه میانگین وزنی معاملات همان روز است؛ روزهای بدون معامله یک محصول با خط به هم وصل شده‌اند.</p>}
        {scale === 'log' && <p className="note">محور عمودی لگاریتمی است: فاصله‌های برابر یعنی نسبت تغییر برابر.</p>}
      </div>
      <div className="panel">
        <div className="panel-head">
          <h2>جدول</h2>
          <span className="unit">{moneyUnit(unit)}{hasVolume ? ' · حجم به تن' : ''}</span>
        </div>
        <DataTable
          caption="جدول قیمت‌ها"
          csvName={`prices-${d.grain}-${unit}`}
          rows={[...rows].reverse()}
          rowKey={(r) => r.x}
          columns={[
            { key: 'x', label: d.grain === 'month' ? 'ماه' : 'روز', sticky: true, render: (r) => (d.grain === 'month' ? jDate(r.x) : jShort(r.x)), csv: (r) => r.x },
            ...d.series.flatMap((s) => [
              {
                key: s.key,
                label: seriesName(s),
                numeric: true,
                render: (r: { i: number }) => money(s.data[r.i], unit),
                csv: (r: { i: number }) => s.data[r.i],
                csvLabel: `${seriesName(s)} (${unit === 'usd' ? 'USD/t' : 'rial/t'})`,
              },
              ...(hasVolume && s.volume
                ? [
                    {
                      key: `${s.key}-v`,
                      label: `حجم ${seriesName(s)}`,
                      numeric: true,
                      render: (r: { i: number }) => tons(s.volume![r.i]),
                      csv: (r: { i: number }) => s.volume![r.i],
                      csvLabel: `${s.name_fa} volume (t)`,
                    },
                  ]
                : []),
            ]),
          ]}
        />
      </div>
    </>
  );
}

function lastIndexOf(data: (number | null)[]): number {
  for (let i = data.length - 1; i >= 0; i--) if (data[i] != null) return i;
  return -1;
}
