import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getFx } from '../api/client';
import type { FxResponse, Grain } from '../api/types';
import { EChart } from '../charts/EChart';
import { lineOption } from '../charts/options';
import { useChartTheme } from '../charts/theme';
import { Legend } from '../components/ChartBits';
import { GlobalControls, ScaleControl, Segmented, spanMonths, useScale, type ScaleMode } from '../components/Controls';
import { DataTable } from '../components/DataTable';
import { Page } from '../components/Layout';
import { periodOptions, periodParam, ProvButton, type ProvTarget } from '../components/Provenance';
import { Empty, Q } from '../components/States';
import { GRAIN_LABEL, jDate, jShort, num, pct, rial } from '../fa';
import { keep } from '../lib/meta';
import { useGlobalParams, useLocalParam } from '../lib/params';

export default function Fx() {
  const { params } = useGlobalParams();
  const [grain, setGrain] = useLocalParam('grain', 'month');
  const [scale, setScale] = useScale(spanMonths(params.from, params.to) > 60);
  const q = useQuery({
    queryKey: ['fx', grain, params.from, params.to],
    queryFn: () => getFx({ grain: grain as Grain, from: params.from, to: params.to }),
    enabled: !!params.to,
    ...keep,
  });
  return (
    <Page title="دلار" sub="دلار بازار آزاد در برابر نیما و فاصله آن‌ها">
      <GlobalControls show={['range']}>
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
      </GlobalControls>
      <Q
        q={q}
        isEmpty={(d) => d.x.length === 0}
        empty={
          <div className="panel">
            <Empty title="نرخ دلار هنوز جمع‌آوری نشده است" hint="جمع‌آور fx_tgju را اجرا کنید و وضعیت آن را در «اجرای جمع‌آورها» ببینید." to="/admin/runs" toLabel="اجرای جمع‌آورها" />
          </div>
        }
      >
        {(d) => <FxBody d={d} grain={grain as Grain} scale={scale} />}
      </Q>
    </Page>
  );
}

function FxBody({ d, grain, scale }: { d: FxResponse; grain: Grain; scale: ScaleMode }) {
  const theme = useChartTheme();
  const get = (k: string) => d.series.find((s) => s.key === k);
  const free = get('free');
  const nima = get('nima');
  const gap = get('gap_pct');
  const lines = [free, nima].filter(Boolean) as NonNullable<typeof free>[];
  const colorOf: Record<string, string> = { free: theme.series[0], nima: theme.series[1], gap_pct: theme.series[0] };
  const rateOption = useMemo(
    () =>
      lineOption({
        theme,
        x: d.x,
        series: lines.map((s) => ({ key: s.key, name: s.name_fa, data: s.data, color: colorOf[s.key] })),
        yFormat: (v) => num(v / 1000, 0),
        valueFormat: (v) => `${rial(v)} ریال`,
        endLabels: true,
        zoom: grain === 'day' || d.x.length > 72,
        logScale: scale === 'log',
      }),
    [d, theme, scale], // eslint-disable-line react-hooks/exhaustive-deps
  );
  const firstNima = nima ? nima.data.findIndex((v) => v != null) : -1;
  const gapOption = useMemo(
    () =>
      gap &&
      lineOption({
        theme,
        x: d.x,
        series: [{ key: 'gap', name: gap.name_fa, data: gap.data, color: theme.series[0] }],
        yFormat: (v) => `${num(v, 0)}٪`,
        valueFormat: (v) => pct(v),
        zoom: grain === 'day' || d.x.length > 72,
        zeroBased: true,
      }),
    [d, theme, gap, grain],
  );
  const rows = d.x.map((x, i) => ({ x, i })).reverse();
  const prov: ProvTarget | null = lines.length
    ? {
        label: 'نرخ دلار',
        dims: [
          { key: 'fx', label: 'نرخ', options: lines.filter((s) => s.data.some((v) => v != null)).map((s) => ({ value: s.key, label: s.name_fa })) },
          { key: 'period', label: grain === 'month' ? 'ماه' : 'روز', options: (v) => periodOptions(d.x, get(v.fx)?.data) },
        ],
        build: (v) => (v.fx && v.period ? { kind: 'fx', fx: v.fx, ...periodParam(v.period) } : null),
      }
    : null;
  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <h2>نرخ دلار</h2>
          <span className="unit">محور: هزار ریال · راهنما: ریال</span>
          <span className="spacer" />
          <ProvButton target={prov} />
        </div>
        <Legend items={lines.map((s) => ({ key: s.key, name: s.name_fa, color: colorOf[s.key] }))} />
        <EChart option={rateOption} height={340} label="نمودار دلار آزاد و نیما" />
        {nima && firstNima > 0 && (
          <p className="note">
            نرخ نیما از {grain === 'month' ? jDate(d.x[firstNima]) : jShort(d.x[firstNima])} در دسترس است؛ پیش از آن خط نیما و فاصله دو نرخ خالی است.
          </p>
        )}
        {nima && firstNima < 0 && <p className="note warn">در این بازه نرخ نیما ثبت نشده است؛ فاصله دو نرخ قابل محاسبه نیست.</p>}
        {scale === 'log' && <p className="note">محور عمودی لگاریتمی است.</p>}
      </div>
      {gapOption && (
        <div className="panel">
          <div className="panel-head">
            <h2>{gap!.name_fa}</h2>
            <span className="unit">درصد بالاتر بودن دلار آزاد از نیما</span>
          </div>
          <EChart option={gapOption} height={220} label="نمودار فاصله دلار آزاد و نیما" />
        </div>
      )}
      <div className="panel">
        <DataTable
          caption="جدول نرخ دلار"
          csvName={`fx-${grain}`}
          rows={rows}
          rowKey={(r) => r.x}
          columns={[
            { key: 'x', label: grain === 'month' ? 'ماه' : 'روز', sticky: true, render: (r) => (grain === 'month' ? jDate(r.x) : jShort(r.x)), csv: (r) => r.x },
            ...d.series.map((s) => ({
              key: s.key,
              label: s.key === 'gap_pct' ? s.name_fa : `${s.name_fa} (ریال)`,
              numeric: true,
              render: (r: { i: number }) => (s.key === 'gap_pct' ? pct(s.data[r.i]) : rial(s.data[r.i])),
              csv: (r: { i: number }) => s.data[r.i],
              csvLabel: s.key,
            })),
          ]}
        />
      </div>
    </>
  );
}
