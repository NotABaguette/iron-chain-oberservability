import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getBalance } from '../api/client';
import type { BalanceMeasure, BalanceResponse, Num } from '../api/types';
import { EChart } from '../charts/EChart';
import { lineOption } from '../charts/options';
import { useChartTheme } from '../charts/theme';
import { Legend } from '../components/ChartBits';
import { GlobalControls, Segmented, SelectField } from '../components/Controls';
import { DataTable } from '../components/DataTable';
import { Page } from '../components/Layout';
import { Empty, Q } from '../components/States';
import { faDigits, MEASURE_LABEL, MONTHS_FA, num, pct, tons } from '../fa';
import { keep, useMeta } from '../lib/meta';
import { useLocalParam } from '../lib/params';

const ident = (x: string) => x;
const kt = (v: number) => num(v / 1000, 0);

export default function Balance() {
  const meta = useMeta();
  const [product, setProduct] = useLocalParam('product', 'billet');
  const [view, setView] = useLocalParam('view', 'monthly');
  const [measure, setMeasure] = useLocalParam('measure', 'production');
  const q = useQuery({ queryKey: ['balance', product], queryFn: () => getBalance(product), ...keep });
  const products = [...(meta.data?.products ?? [])].sort((a, b) => a.sort_order - b.sort_order);
  return (
    <Page title="تولید و مصرف" sub="آمار ملی (انجمن تولیدکنندگان فولاد) و جمع شرکت‌های بورسی (کدال)">
      <GlobalControls show={[]}>
        <SelectField label="محصول" value={product} options={products.map((p) => ({ value: p.code, label: p.name_fa }))} onChange={setProduct} />
        <Segmented
          label="نما"
          value={view}
          options={[
            { value: 'monthly', label: 'ماهانه' },
            { value: 'cumulative', label: 'تجمعی از ابتدای سال' },
          ]}
          onChange={setView}
        />
        <Segmented
          label="سنجه مقایسه سال‌ها"
          value={measure}
          options={(['production', 'import', 'export', 'consumption'] as const).map((m) => ({ value: m, label: MEASURE_LABEL[m] }))}
          onChange={setMeasure}
        />
      </GlobalControls>
      <Q q={q}>{(d) => <BalanceBody d={d} view={view as 'monthly' | 'cumulative'} measure={measure as BalanceMeasure} />}</Q>
    </Page>
  );
}

function BalanceBody({ d, view, measure }: { d: BalanceResponse; view: 'monthly' | 'cumulative'; measure: BalanceMeasure }) {
  const theme = useChartTheme();
  const [yearParam, setYear] = useLocalParam('year', '');
  const [cyearParam, setCyear] = useLocalParam('cyear', '');
  // national years with any entered value, newest first; at most six lines in the year-over-year chart
  const natYears = [...d.years]
    .filter((y) => d.measures.some((m) => (d.monthly[m]?.[String(y)] ?? []).some((v) => v != null)))
    .sort((a, b) => b - a);
  const years = natYears.slice(0, 6);
  const yearColor = (y: number) => theme.series[years.indexOf(y) % 8];
  const table = view === 'monthly' ? d.monthly : d.cumulative;
  const yearsWithData = years.filter((y) => (d.monthly.production?.[String(y)] ?? []).some((v) => v != null));
  const year = Number(yearParam) || yearsWithData[0] || years[0];
  const viewLabel = view === 'monthly' ? 'ماهانه' : 'تجمعی';

  const yoy = useMemo(() => {
    const m = table[measure] ?? {};
    return lineOption({
      theme,
      x: MONTHS_FA,
      xLabel: ident,
      xTooltip: ident,
      series: years
        .slice()
        .reverse()
        .map((y) => ({ key: String(y), name: faDigits(y), data: m[String(y)] ?? Array(12).fill(null), color: yearColor(y) })),
      yFormat: kt,
      valueFormat: (v) => `${tons(v)} تن`,
      endLabels: true,
      zeroBased: true,
    });
  }, [d, view, measure, theme]); // eslint-disable-line react-hooks/exhaustive-deps

  const mix = useMemo(() => {
    const parts: BalanceMeasure[] = ['production', 'consumption', 'import', 'export'];
    return lineOption({
      theme,
      x: MONTHS_FA,
      xLabel: ident,
      xTooltip: ident,
      series: parts.map((p, i) => ({ key: p, name: MEASURE_LABEL[p], data: table[p]?.[String(year)] ?? Array(12).fill(null), color: theme.series[i], type: 'bar' as const })),
      yFormat: kt,
      valueFormat: (v) => `${tons(v)} تن`,
    });
  }, [d, view, year, theme]); // eslint-disable-line react-hooks/exhaustive-deps

  const codalYears = [...new Set([...Object.keys(d.codal.production), ...Object.keys(d.codal.sales)])].map(Number).sort((a, b) => b - a);
  const codalYear = codalYears.includes(Number(cyearParam)) ? Number(cyearParam) : codalYears[0];
  const cum = (a: Num[] | undefined) => {
    let c = 0;
    return (a ?? []).map((v) => (v == null ? null : (c += v)));
  };
  const codalProd = d.codal.production[String(codalYear)];
  const codalSales = d.codal.sales[String(codalYear)];
  const natProd = d.monthly.production?.[String(codalYear)];
  const codalCmp = useMemo(() => {
    if (codalYear == null) return null;
    const f = view === 'monthly' ? (a: Num[] | undefined) => a ?? Array(12).fill(null) : cum;
    return lineOption({
      theme,
      x: MONTHS_FA,
      xLabel: ident,
      xTooltip: ident,
      series: [
        ...(d.has_national ? [{ key: 'nat', name: 'تولید ملی', data: f(natProd), color: theme.series[0] }] : []),
        { key: 'cp', name: 'تولید شرکت‌های بورسی', data: f(codalProd), color: theme.series[1] },
        { key: 'cs', name: 'فروش شرکت‌های بورسی', data: f(codalSales), color: theme.series[2] },
      ],
      yFormat: kt,
      valueFormat: (v) => `${tons(v)} تن`,
      endLabels: true,
      zeroBased: true,
    });
  }, [d, codalYear, view, theme]); // eslint-disable-line react-hooks/exhaustive-deps
  const shareOpt = useMemo(
    () =>
      codalYear == null
        ? null
        : lineOption({
            theme,
            x: MONTHS_FA,
            xLabel: ident,
            xTooltip: ident,
            series: [{ key: 'share', name: 'سهم از تولید ملی', data: d.codal.share_pct[String(codalYear)] ?? [], color: theme.series[0] }],
            yFormat: (v) => `${num(v, 0)}٪`,
            valueFormat: (v) => pct(v),
            zeroBased: true,
          }),
    [d, codalYear, theme],
  );

  const yearOptions = natYears.map((y) => ({ value: String(y), label: faDigits(y) }));
  const codalYearOptions = codalYears.map((y) => ({ value: String(y), label: faDigits(y) }));

  return (
    <>
      {!d.has_national ? (
        <div className="panel">
          <Empty
            title={`آمار ملی «${d.name_fa}» هنوز وارد نشده است`}
            hint="آمار ماهانه انجمن تولیدکنندگان فولاد را از «مدیریت داده › آمار ملی» وارد و تأیید کنید."
            to="/admin/national"
            toLabel="ورود آمار ملی"
          />
        </div>
      ) : (
        <>
          <div className="panel">
            <div className="panel-head">
              <h2>
                {MEASURE_LABEL[measure]} {d.name_fa} — مقایسه سال‌ها ({viewLabel})
              </h2>
              {natYears.length > years.length && <span className="unit">{faDigits(years.length)} سال آخر</span>}
              <span className="unit">محور: هزار تن · راهنما: تن</span>
            </div>
            <Legend items={years.slice().reverse().map((y) => ({ key: String(y), name: faDigits(y), color: yearColor(y) }))} />
            <EChart option={yoy} height={300} label={`مقایسه ${MEASURE_LABEL[measure]} سال‌ها`} />
          </div>
          <div className="panel">
            <div className="panel-head">
              <h2>تولید، مصرف ظاهری، واردات و صادرات ({viewLabel})</h2>
              <span className="unit">هزار تن · مصرف ظاهری = تولید + واردات − صادرات</span>
              <span className="spacer" />
              <SelectField label="سال" value={String(year)} options={yearOptions} onChange={setYear} />
            </div>
            <Legend kind="box" items={(['production', 'consumption', 'import', 'export'] as const).map((p, i) => ({ key: p, name: MEASURE_LABEL[p], color: theme.series[i] }))} />
            <EChart option={mix} height={300} label="تولید و مصرف ماهانه" />
            <DataTable
              caption="جدول تولید و مصرف"
              csvName={`balance-${d.product}-${year}-${view}`}
              rows={MONTHS_FA.map((m, i) => ({ m, i }))}
              rowKey={(r) => r.m}
              columns={[
                { key: 'm', label: 'ماه', render: (r) => r.m, csv: (r) => r.i + 1 },
                ...d.measures.map((ms) => ({
                  key: ms,
                  label: `${MEASURE_LABEL[ms]} (تن)`,
                  numeric: true,
                  render: (r: { i: number }) => tons(table[ms]?.[String(year)]?.[r.i]),
                  csv: (r: { i: number }) => table[ms]?.[String(year)]?.[r.i],
                  csvLabel: ms,
                })),
              ]}
            />
          </div>
        </>
      )}
      <div className="panel">
        <div className="panel-head">
          <h2>جمع شرکت‌های بورسی (کدال){codalYear != null ? ` — ${faDigits(codalYear)}` : ''}</h2>
          <span className="unit">هزار تن · {d.codal.companies.length ? `شرکت‌ها: ${d.codal.companies.join('، ')}` : ''} · فقط شرکت‌های پیگیری‌شده، نه کل کشور</span>
          <span className="spacer" />
          {codalYearOptions.length > 1 && <SelectField label="سال" value={String(codalYear)} options={codalYearOptions} onChange={setCyear} />}
        </div>
        {codalYear == null || !codalCmp ? (
          <Empty title={`داده کدالی برای «${d.name_fa}» نیست`} hint="شرکت تولیدکننده این محصول در فهرست نمادهای پیگیری‌شده نیست یا گزارش آن هنوز خوانده نشده است." to="/codal" toLabel="صفحه کدال" />
        ) : (
          <div className="grid-2">
            <div>
              <Legend
                items={[
                  ...(d.has_national ? [{ key: 'nat', name: 'تولید ملی', color: theme.series[0] }] : []),
                  { key: 'cp', name: 'تولید شرکت‌های بورسی', color: theme.series[1] },
                  { key: 'cs', name: 'فروش شرکت‌های بورسی', color: theme.series[2] },
                ]}
              />
              <EChart option={codalCmp} height={260} label="تولید و فروش شرکت‌های بورسی" />
              {(codalProd ?? []).some((v) => v == null) && (
                <p className="note">ماه‌های خالی: گزارش ماهانه کدال آن ماه خوانده نشده است (صفر نیست).</p>
              )}
            </div>
            <div>
              <h3 style={{ marginBottom: 4 }}>سهم شرکت‌های بورسی از تولید ملی (٪)</h3>
              {d.has_national && shareOpt ? (
                <EChart option={shareOpt} height={250} label="سهم شرکت‌های بورسی از تولید ملی" />
              ) : (
                <Empty title="سهم قابل محاسبه نیست" hint="برای محاسبه سهم، آمار ملی لازم است." to="/admin/national" toLabel="ورود آمار ملی" />
              )}
            </div>
          </div>
        )}
      </div>
    </>
  );
}
