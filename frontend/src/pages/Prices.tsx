import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getPrices } from '../api/client';
import type { Grain, PriceSeriesResponse } from '../api/types';
import { EChart } from '../charts/EChart';
import { lineOption } from '../charts/options';
import { useChartTheme, useStableSlots } from '../charts/theme';
import { ProductChips, Legend } from '../components/ChartBits';
import { GlobalControls, ScaleControl, Segmented, spanMonths, useScale, type ScaleMode } from '../components/Controls';
import { DataTable } from '../components/DataTable';
import { Page } from '../components/Layout';
import { periodOptions, periodParam, ProvButton, type ProvTarget } from '../components/Provenance';
import { Empty, Q } from '../components/States';
import { GRAIN_LABEL, jDate, jShort, money, moneyUnit, num, toPlot, tons } from '../fa';
import { keep, useMeta } from '../lib/meta';
import { useGlobalParams, useLocalParam } from '../lib/params';

export default function Prices() {
  const meta = useMeta();
  const { params } = useGlobalParams();
  const [productsParam, setProducts] = useLocalParam('products', 'billet,rebar,hrc');
  const [grain, setGrain] = useLocalParam('grain', 'month');
  const selected = productsParam.split(',').filter(Boolean);
  const theme = useChartTheme();
  const slots = useStableSlots(selected);
  const colors = Object.fromEntries(selected.map((c) => [c, theme.series[slots[c] % 8]]));

  const q = useQuery({
    queryKey: ['prices', selected.join(','), params.source, params.unit, grain, params.from, params.to],
    queryFn: () => getPrices({ products: selected, source: params.source, unit: params.unit, grain: grain as Grain, from: params.from, to: params.to }),
    enabled: selected.length > 0 && !!params.to,
    ...keep,
  });
  const [scale, setScale] = useScale(params.unit === 'rial' && spanMonths(params.from, params.to) > 60);
  const sourceName = meta.data?.sources.find((s) => s.code === params.source)?.name_fa ?? params.source;
  const products = [...(meta.data?.products ?? [])].sort((a, b) => a.sort_order - b.sort_order);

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
          {(d) => <PricesBody d={d} colors={colors} sourceName={sourceName} scale={scale} source={params.source} />}
        </Q>
      )}
    </Page>
  );
}

/** «منبع» for the price chart: choose the product and the month (or day) in the panel. */
function pricesTarget(d: PriceSeriesResponse, source: string): ProvTarget | null {
  const withData = d.series.filter((s) => s.data.some((v) => v != null));
  if (!withData.length) return null;
  return {
    label: 'قیمت‌های نمودار',
    dims: [
      { key: 'product', label: 'محصول', options: withData.map((s) => ({ value: s.key, label: s.name_fa })) },
      {
        key: 'period',
        label: d.grain === 'month' ? 'ماه' : 'روز',
        options: (v) => periodOptions(d.x, withData.find((s) => s.key === v.product)?.data),
      },
    ],
    build: (v) => (v.product && v.period ? { kind: 'price', product: v.product, source, ...periodParam(v.period) } : null),
  };
}

function PricesBody({ d, colors, sourceName, scale, source }: { d: PriceSeriesResponse; colors: Record<string, string>; sourceName: string; scale: ScaleMode; source: string }) {
  const theme = useChartTheme();
  const unit = d.unit;
  const option = useMemo(
    () =>
      lineOption({
        theme,
        x: d.x,
        series: d.series.map((s) => ({ key: s.key, name: s.name_fa, data: s.data.map((v) => toPlot(v, unit)), color: colors[s.key] ?? theme.series[0] })),
        yFormat: (v) => num(v, 0),
        valueFormat: (v) => `${num(v, 1)} ${moneyUnit(unit)}`,
        endLabels: true,
        zoom: d.grain === 'day' || d.x.length > 72,
        logScale: scale === 'log',
        connectNulls: d.grain === 'day',
      }),
    [d, theme, colors, unit, scale],
  );
  const rows = d.x.map((x, i) => ({ x, i }));
  const missing = d.series.filter((s) => s.data.every((v) => v == null));
  // series whose data stops well before the end of the range (e.g. scrap after 1393)
  const lastX = d.x[d.x.length - 1];
  const stale = d.series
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
          <ProvButton target={pricesTarget(d, source)} />
        </div>
        <Legend items={d.series.map((s) => ({ key: s.key, name: s.name_fa, color: colors[s.key] }))} />
        <EChart option={option} height={360} label={`نمودار قیمت ${d.series.map((s) => s.name_fa).join('، ')}`} />
        {missing.length > 0 && (
          <p className="note warn">
            در این بازه و منبع قیمتی ثبت نشده است: {missing.map((s) => s.name_fa).join('، ')}
            {missing.length < d.series.length ? ' (این سری‌ها در نمودار خالی‌اند، نه صفر).' : '.'}
          </p>
        )}
        {stale.length > 0 && (
          <p className="note">
            {stale.map(({ s, i }) => `آخرین قیمت ${s.name_fa}: ${d.grain === 'month' ? jDate(d.x[i]) : jShort(d.x[i])}`).join(' · ')} — پس از آن داده‌ای در این منبع نیست.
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
                label: s.name_fa,
                numeric: true,
                render: (r: { i: number }) => money(s.data[r.i], unit),
                csv: (r: { i: number }) => s.data[r.i],
                csvLabel: `${s.name_fa} (${unit === 'usd' ? 'USD/t' : 'rial/t'})`,
              },
              ...(hasVolume && s.volume
                ? [
                    {
                      key: `${s.key}-v`,
                      label: `حجم ${s.name_fa}`,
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
