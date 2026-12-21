import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getCodalBillet, getCodalCompany, getCodalLetters } from '../api/client';
import type { CodalBilletResponse, CodalCompanyResponse } from '../api/types';
import { EChart } from '../charts/EChart';
import { lineOption } from '../charts/options';
import { useChartTheme, useStableSlots } from '../charts/theme';
import { Legend } from '../components/ChartBits';
import { GlobalControls, ScaleControl, SelectField, spanMonths, useScale, type ScaleMode } from '../components/Controls';
import { DataTable } from '../components/DataTable';
import { Page } from '../components/Layout';
import { KHUZESTAN, periodOptions, ProvButton, type ProvTarget } from '../components/Provenance';
import { Empty, Q } from '../components/States';
import {
  CARRIER_LABEL,
  CODAL_CARRIER_UNIT,
  DASH,
  faDigits,
  jDate,
  MARKET_LABEL,
  millionRial,
  money,
  moneyUnit,
  num,
  PARSE_STATUS_LABEL,
  rial,
  toPlot,
  tons,
  usd,
} from '../fa';
import { keep, useMeta, useProductNames } from '../lib/meta';
import { useGlobalParams, useLocalParam } from '../lib/params';

/** Codal links should be absolute; guard against site-relative ones so they never open inside this app. */
const codalHref = (u: string | null) => (!u ? null : u.startsWith('/') ? `https://www.codal.ir${u}` : u);

export default function Codal() {
  return (
    <Page title="کدال" sub="گزارش‌های ماهانه فعالیت شرکت‌های بورسی">
      <BilletSection />
      <CompanySection />
      <LettersSection />
    </Page>
  );
}

// ------------------------------------------------------------------ Khuzestan billet rate
function BilletSection() {
  const { params } = useGlobalParams();
  const q = useQuery({
    queryKey: ['codal-billet', params.from, params.to],
    queryFn: () => getCodalBillet({ from: params.from, to: params.to }),
    enabled: !!params.to,
    ...keep,
  });
  const [scale, setScale] = useScale(params.unit === 'rial' && spanMonths(params.from, params.to) > 60);
  return (
    <>
      <GlobalControls show={['unit', 'range']}>
        <ScaleControl value={scale} onChange={setScale} />
      </GlobalControls>
      <div className="panel">
        <div className="panel-head">
          <h2>نرخ شمش فولاد خوزستان (بلوم، بیلت)</h2>
          <span className="unit">مبلغ فروش یک‌ماهه ÷ مقدار · {moneyUnit(params.unit)}</span>
        </div>
        <Q
          q={q}
          isEmpty={(d) => d.rows.length === 0}
          empty={<Empty title="برای این بازه گزارش ماهانه خوانده‌شده‌ای از فولاد خوزستان نیست" hint="گزارش‌های کدال از حدود ۱۳۹۶ به بعد بارگذاری می‌شوند؛ بازه «همه» را امتحان کنید یا وضعیت جمع‌آور کدال را ببینید." to="/admin/runs" toLabel="اجرای جمع‌آورها" />}
        >
          {(d) => <BilletBody d={d} unit={params.unit} scale={scale} />}
        </Q>
      </div>
    </>
  );
}

type BilletRow = CodalBilletResponse['rows'][number];
function BilletBody({ d, unit, scale }: { d: CodalBilletResponse; unit: string; scale: ScaleMode }) {
  const theme = useChartTheme();
  const usdUnit = unit === 'usd';
  const lines = [
    { key: 'domestic', name: 'داخلی', get: (r: BilletRow) => (usdUnit ? r.domestic_rate_usd : r.domestic_rate) },
    { key: 'export', name: 'صادراتی', get: (r: BilletRow) => (usdUnit ? r.export_rate_usd : r.export_rate) },
    { key: 'blend', name: 'میانگین وزنی', get: (r: BilletRow) => (usdUnit ? r.blend_rate_usd : r.blend_rate) },
  ];
  const noExport = d.rows.filter((r) => r.export_rate == null).length;
  const option = useMemo(
    () =>
      lineOption({
        theme,
        x: d.rows.map((r) => r.ym),
        series: lines.map((l, i) => ({ key: l.key, name: l.name, data: d.rows.map((r) => toPlot(l.get(r), unit)), color: theme.series[i] })),
        yFormat: (v) => num(v, 0),
        valueFormat: (v) => `${num(v, 1)} ${moneyUnit(unit)}`,
        logScale: scale === 'log',
        zoom: d.rows.length > 72,
      }),
    [d, unit, theme, scale], // eslint-disable-line react-hooks/exhaustive-deps
  );
  const rates = (k: string) => d.rows.map((r) => (k === 'export' ? r.export_rate : k === 'blend' ? r.blend_rate : r.domestic_rate));
  const prov: ProvTarget = {
    label: 'نرخ شمش فولاد خوزستان',
    dims: [
      { key: 'market', label: 'بازار', options: lines.filter((l) => rates(l.key).some((v) => v != null)).map((l) => ({ value: l.key, label: l.name })) },
      { key: 'ym', label: 'ماه', options: (v) => periodOptions(d.rows.map((r) => r.ym), rates(v.market)) },
    ],
    build: (v) => (v.market && v.ym ? { kind: 'codal', ticker: KHUZESTAN, product: 'billet', market: v.market, ym: v.ym } : null),
  };
  return (
    <>
      <div className="legend-row">
        <Legend items={lines.map((l, i) => ({ key: l.key, name: l.name, color: theme.series[i] }))} />
        <ProvButton target={prov} />
      </div>
      <EChart option={option} height={300} label="نمودار نرخ شمش فولاد خوزستان" />
      {noExport > 0 && <p className="note">در {num(noExport)} ماه فروش صادراتی گزارش نشده است؛ خط صادراتی در آن ماه‌ها خالی است و میانگین وزنی همان نرخ داخلی است.</p>}
      <DataTable
        caption="جدول نرخ شمش فولاد خوزستان"
        csvName="codal-billet"
        tall
        rows={[...d.rows].reverse()}
        rowKey={(r) => r.ym}
        columns={[
          { key: 'ym', label: 'ماه', sticky: true, render: (r) => jDate(r.ym), csv: (r) => r.ym },
          { key: 'dr', label: `نرخ داخلی (${moneyUnit('rial')})`, numeric: true, render: (r) => millionRial(r.domestic_rate), csv: (r) => r.domestic_rate, csvLabel: 'domestic_rate (rial/t)' },
          { key: 'dq', label: 'فروش داخلی (تن)', numeric: true, render: (r) => tons(r.domestic_qty), csv: (r) => r.domestic_qty },
          { key: 'er', label: 'نرخ صادراتی', numeric: true, render: (r) => millionRial(r.export_rate), csv: (r) => r.export_rate, csvLabel: 'export_rate (rial/t)' },
          { key: 'eq', label: 'صادرات (تن)', numeric: true, render: (r) => tons(r.export_qty), csv: (r) => r.export_qty },
          { key: 'br', label: 'میانگین وزنی', numeric: true, render: (r) => millionRial(r.blend_rate), csv: (r) => r.blend_rate, csvLabel: 'blend_rate (rial/t)' },
          { key: 'pq', label: 'تولید (تن)', numeric: true, render: (r) => tons(r.prod_qty), csv: (r) => r.prod_qty },
          { key: 'fx', label: 'دلار آزاد (ریال)', numeric: true, render: (r) => rial(r.usd_free), csv: (r) => r.usd_free },
          { key: 'du', label: 'نرخ داخلی (دلار/تن)', numeric: true, render: (r) => usd(r.domestic_rate_usd), csv: (r) => r.domestic_rate_usd },
          { key: 'eu', label: 'نرخ صادراتی (دلار/تن)', numeric: true, render: (r) => usd(r.export_rate_usd), csv: (r) => r.export_rate_usd },
          { key: 'bu', label: 'میانگین وزنی (دلار/تن)', numeric: true, render: (r) => usd(r.blend_rate_usd), csv: (r) => r.blend_rate_usd },
          { key: 'am', label: 'اصلاحیه', render: (r) => (r.is_amendment ? <span className="badge warn">اصلاحیه</span> : ''), csv: (r) => (r.is_amendment ? 'yes' : '') },
          {
            key: 'link',
            label: 'گزارش',
            stickyEnd: true,
            render: (r) =>
              r.url ? (
                <a href={codalHref(r.url)!} target="_blank" rel="noopener noreferrer" title={`شماره پیگیری ${r.tracing_no ?? ''}`}>
                  {r.tracing_no ? faDigits(r.tracing_no) : 'کدال'} ↗
                </a>
              ) : (
                DASH
              ),
            csv: (r) => codalHref(r.url),
          },
        ]}
      />
    </>
  );
}

// ------------------------------------------------------------------ one company
function CompanySection() {
  const meta = useMeta();
  const companies = meta.data?.companies ?? [];
  const [ticker, setTicker] = useLocalParam('ticker', companies[0]?.ticker ?? 'فخوز');
  const q = useQuery({ queryKey: ['codal-company', ticker], queryFn: () => getCodalCompany(ticker), enabled: !!ticker, ...keep });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>شرکت‌ها</h2>
        <span className="spacer" />
        <SelectField label="شرکت" value={ticker} options={companies.map((c) => ({ value: c.ticker, label: `${c.ticker} — ${c.name_fa}` }))} onChange={setTicker} />
      </div>
      <Q
        q={q}
        isEmpty={(d) => d.x.length === 0}
        empty={<Empty title="برای این شرکت گزارش خوانده‌شده‌ای نیست" hint="فهرست گزارش‌ها و وضعیت خواندن آن‌ها را در پایین همین صفحه ببینید." />}
      >
        {(d) => <CompanyBody d={d} />}
      </Q>
    </div>
  );
}

function CompanyBody({ d }: { d: CodalCompanyResponse }) {
  const theme = useChartTheme();
  const [ymParam, setYm] = useLocalParam('cym', '');
  const ym = d.x.includes(ymParam) ? ymParam : d.x[d.x.length - 1];
  const i = d.x.indexOf(ym);
  const keyOf = (p: CodalCompanyResponse['products'][number]) => `${p.raw_name}|${p.market}`;
  const shown = d.products.slice(0, 8);
  const slots = useStableSlots(shown.map(keyOf));
  const color = (k: string) => theme.series[(slots[k] ?? 0) % 8];
  const label = (p: CodalCompanyResponse['products'][number]) => `${p.raw_name} (${MARKET_LABEL[p.market] ?? p.market})`;
  const names = useProductNames();
  // One «منبع» for the month's tables: the company's total sales, or one mapped product and market.
  const provOptions = [
    ...(d.products.some((p) => p.amount[i] != null) ? [{ value: '', label: 'جمع فروش' }] : []),
    ...[...new Map(d.products.filter((p) => p.product && p.rate[i] != null).map((p) => [`${p.product}|${p.market}`, `${names(p.product!)} — ${MARKET_LABEL[p.market] ?? p.market}`])).entries()].map(([value, l]) => ({ value, label: l })),
  ];
  const prov: ProvTarget | null = provOptions.length
    ? {
        label: `${d.name_fa} — ${jDate(ym)}`,
        dims: [{ key: 'what', label: 'کدام عدد', options: provOptions }],
        build: (v) => {
          const [product, market] = (v.what ?? '').split('|');
          return { kind: 'codal', ticker: d.ticker, ym, ...(product ? { product, market } : {}) };
        },
      }
    : null;
  const option = useMemo(
    () =>
      lineOption({
        theme,
        x: d.x,
        series: shown.map((p) => ({ key: keyOf(p), name: label(p), data: p.rate.map((v) => toPlot(v, 'rial')), color: color(keyOf(p)) })),
        yFormat: (v) => num(v, 0),
        valueFormat: (v) => `${num(v, 1)} ${moneyUnit('rial')}`,
        endLabels: true,
      }),
    [d, theme], // eslint-disable-line react-hooks/exhaustive-deps
  );
  return (
    <>
      <h3>نرخ فروش محصولات</h3>
      <Legend items={shown.map((p) => ({ key: keyOf(p), name: label(p), color: color(keyOf(p)) }))} />
      <EChart option={option} height={280} label={`نرخ فروش محصولات ${d.name_fa}`} />
      {d.products.length > 8 && <p className="note">فقط هشت ردیف اول در نمودار؛ همه در جدول.</p>}
      <div className="controls" style={{ marginTop: 10 }}>
        <SelectField label="ماه جدول‌ها" value={ym} options={[...d.x].reverse().map((m) => ({ value: m, label: jDate(m) }))} onChange={setYm} />
        <span className="small muted">مبالغ به میلیون ریال · برق به مگاوات‌ساعت، گاز و آب به مترمکعب</span>
        <ProvButton target={prov} />
      </div>
      <div className="grid-2">
        <div>
          <h3 style={{ marginBottom: 4 }}>تولید و فروش — {jDate(ym)}</h3>
          <DataTable
            caption="تولید و فروش"
            rows={d.products}
            rowKey={keyOf}
            columns={[
              { key: 'n', label: 'محصول', render: (p) => p.raw_name },
              { key: 'm', label: 'بازار', render: (p) => MARKET_LABEL[p.market] ?? p.market },
              { key: 'r', label: `نرخ (${moneyUnit('rial')})`, numeric: true, render: (p) => money(p.rate[i], 'rial') },
              { key: 's', label: 'فروش (تن)', numeric: true, render: (p) => tons(p.sales_qty[i]) },
              { key: 'p', label: 'تولید (تن)', numeric: true, render: (p) => tons(p.prod_qty[i]) },
              { key: 'a', label: 'مبلغ (میلیون ریال)', numeric: true, render: (p) => num(p.amount[i]) },
              { key: 'map', label: 'نگاشت', render: (p) => (p.product ? '' : <span className="badge warn">نگاشت نشده</span>) },
            ]}
          />
        </div>
        <div>
          <h3 style={{ marginBottom: 4 }}>انرژی — {jDate(ym)}</h3>
          <DataTable
            caption="مصرف و هزینه انرژی"
            rows={d.energy}
            rowKey={(e) => e.carrier}
            columns={[
              { key: 'c', label: 'حامل', render: (e) => CARRIER_LABEL[e.carrier] ?? e.carrier },
              { key: 'q', label: 'مقدار', numeric: true, render: (e) => `${num(e.qty[i])} ${CODAL_CARRIER_UNIT[e.carrier] ?? ''}` },
              { key: 'r', label: 'نرخ (ریال بر واحد)', numeric: true, render: (e) => (e.rate[i] == null ? DASH : `${rial(e.rate[i])} ریال/${CODAL_CARRIER_UNIT[e.carrier] ?? 'واحد'}`) },
              { key: 'a', label: 'مبلغ (میلیون ریال)', numeric: true, render: (e) => num(e.amount[i]) },
            ]}
          />
          <h3 style={{ margin: '12px 0 4px' }}>خرید مواد اولیه — {jDate(ym)}</h3>
          <DataTable
            caption="خرید مواد اولیه"
            rows={d.inputs}
            rowKey={(r) => r.raw_name}
            columns={[
              { key: 'n', label: 'ماده', render: (r) => r.raw_name },
              { key: 'q', label: 'مقدار (تن)', numeric: true, render: (r) => tons(r.qty[i]) },
              { key: 'r', label: `نرخ (${moneyUnit('rial')})`, numeric: true, render: (r) => money(r.rate[i], 'rial') },
              { key: 'a', label: 'مبلغ (میلیون ریال)', numeric: true, render: (r) => num(r.amount[i]) },
            ]}
          />
        </div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ report list
function LettersSection() {
  const meta = useMeta();
  const [ticker, setTicker] = useLocalParam('lticker', '');
  const [status, setStatus] = useLocalParam('lstatus', '');
  const q = useQuery({ queryKey: ['codal-letters', ticker, status], queryFn: () => getCodalLetters({ ticker: ticker || undefined, status: status || undefined }), ...keep });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>گزارش‌ها</h2>
        <span className="spacer" />
        <SelectField
          label="شرکت"
          value={ticker}
          options={[{ value: '', label: 'همه' }, ...(meta.data?.companies ?? []).map((c) => ({ value: c.ticker, label: c.ticker }))]}
          onChange={setTicker}
        />
        <SelectField
          label="وضعیت خواندن"
          value={status}
          options={[{ value: '', label: 'همه' }, ...Object.entries(PARSE_STATUS_LABEL).map(([value, label]) => ({ value, label }))]}
          onChange={setStatus}
        />
      </div>
      <Q q={q} isEmpty={(d) => d.length === 0} empty={<Empty title="گزارشی با این شرایط نیست" hint="فیلترها را تغییر دهید یا جمع‌آور کدال را اجرا کنید." />}>
        {(rows) => (
          <DataTable
            caption="فهرست گزارش‌های کدال"
            tall
            rows={rows}
            rowKey={(r) => String(r.tracing_no)}
            columns={[
              { key: 't', label: 'نماد', render: (r) => r.ticker },
              { key: 'title', label: 'عنوان', render: (r) => <span style={{ whiteSpace: 'normal' }}>{r.title}</span> },
              { key: 'pe', label: 'پایان دوره', render: (r) => jDate(r.period_end) },
              { key: 'pd', label: 'انتشار', render: (r) => <span className="ltr">{faDigits(r.publish_dt)}</span> },
              { key: 'am', label: 'اصلاحیه', render: (r) => (r.is_amendment ? <span className="badge warn">اصلاحیه</span> : '') },
              {
                key: 's',
                label: 'وضعیت',
                render: (r) => (
                  <span className={`badge ${r.parse_status === 'parsed' ? 'good' : r.parse_status === 'failed' ? 'bad' : r.parse_status === 'needs_review' ? 'warn' : ''}`}>
                    {PARSE_STATUS_LABEL[r.parse_status] ?? r.parse_status}
                  </span>
                ),
              },
              {
                key: 'u',
                label: 'لینک',
                stickyEnd: true,
                render: (r) =>
                  r.url ? (
                    <a href={codalHref(r.url)!} target="_blank" rel="noopener noreferrer">
                      {faDigits(r.tracing_no)} ↗
                    </a>
                  ) : (
                    DASH
                  ),
              },
            ]}
          />
        )}
      </Q>
    </div>
  );
}
