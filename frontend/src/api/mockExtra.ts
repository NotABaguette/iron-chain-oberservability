// Mock for the newer contract sections: data quality, provenance, global market series and
// their imports, data admin (sources, reset, re-collect, own files) and password change.
// Re-exported by ./mock so `call(real, fake)` finds these functions there.
import { ApiError } from './errors';
import type * as T from './types';
import { me, SETTLEMENT_FA } from './mock';

// The session lives in ./mock (localStorage in the browser, memory in Node); read it from there.
// ./mock re-exports this module, so the import is circular; it is only used at call time.
function session(): T.Me {
  return me();
}
function requireEditor() {
  if (session().role !== 'editor') throw new ApiError(403, 'دسترسی فقط برای نقش ویرایشگر');
}
const clone = <X>(x: X): X => JSON.parse(JSON.stringify(x)) as X;
const NOW = '2026-12-21T08:30:00Z';

// ---------------------------------------------------------------- password
const passwords = new Map<string, string>();
export function changePassword(body: T.PasswordChange): T.OkResponse {
  const me = session();
  const current = passwords.get(me.username);
  if (!body.current || (current != null && body.current !== current)) throw new ApiError(403, 'رمز فعلی درست نیست.');
  if (body.new.length < 8) throw new ApiError(422, 'رمز تازه باید دست‌کم ۸ نویسه باشد.');
  passwords.set(me.username, body.new);
  return { ok: true };
}

// ---------------------------------------------------------------- quality
export function quality(): T.Quality {
  session();
  const run = (at: string, rows: number, status = 'ok'): T.QualityRun => ({ at, status, rows });
  return {
    generated_at: NOW,
    overall: 'warn',
    today: '1405/09/30',
    sources: [
      {
        source: 'ime',
        name_fa: 'بورس کالا',
        status: 'ok',
        last_date: '1405/09/29',
        last_run: run('2026-12-20T15:30:00Z', 118),
        summary_fa: 'معاملات تا 1405/09/29 رسیده است.',
        threshold_days: 4,
        issues: [{ level: 'warn', code: 'outlier', message_fa: 'دو معامله با قیمتی دور از میانهٔ ماه (شمش، 1405/09)', detail: { count: 2 } }],
      },
      {
        source: 'codal',
        name_fa: 'کدال',
        status: 'warn',
        last_date: '1405/08',
        last_run: run('2026-12-20T03:10:00Z', 6),
        summary_fa: 'گزارش‌های آذر هنوز منتشر نشده‌اند؛ چهار شرکت در صف دریافت تاریخچه‌اند.',
        threshold_days: 45,
        issues: [
          { level: 'warn', code: 'cooldown', message_fa: 'کدال درخواست‌ها را تا 24 ساعت محدود کرده است؛ دور بعد فردا.', detail: {} },
          { level: 'warn', code: 'identity', message_fa: 'نام شرکت «کگهر» در کدال با فهرست ما یکی نیست.', detail: { ticker: 'کگهر' } },
        ],
      },
      {
        source: 'fx',
        name_fa: 'دلار (TGJU)',
        status: 'ok',
        last_date: '1405/09/29',
        last_run: run('2026-12-20T12:00:00Z', 1),
        summary_fa: 'نرخ آزاد و نیما تا دیروز.',
        threshold_days: 3,
        issues: [],
      },
      {
        source: 'global',
        name_fa: 'قیمت‌های جهانی',
        status: 'fail',
        last_date: '1405/09/10',
        last_run: run('2026-12-01T09:00:00Z', 0, 'failed'),
        summary_fa: 'آخرین فایل پلاتس 20 روز پیش وارد شده است.',
        threshold_days: 10,
        issues: [{ level: 'fail', code: 'stale', message_fa: 'سنگ آهن 62٪ (IODEX) بیش از 10 روز مقدار تازه ندارد.', detail: { age_days: 20, threshold_days: 10 } }],
      },
      { source: 'manual', name_fa: 'ورود دستی', status: 'empty', last_date: null, last_run: null, summary_fa: 'هنوز قیمتی دستی ثبت نشده است.', issues: [] },
    ],
    completeness: [
      { source: 'ime', key: 'billet', name_fa: 'شمش', first: '1390/01', last: '1405/09', expected: 189, present: 186, pct: 98.4, missing: ['1397/02', '1393/11', '1391/05'], unit: 'month' },
      { source: 'ime', key: 'rebar', name_fa: 'میلگرد', first: '1387/01', last: '1405/09', expected: 225, present: 225, pct: 100, missing: [], unit: 'month' },
      {
        source: 'ime',
        key: 'ore',
        name_fa: 'سنگ آهن دانه‌بندی',
        first: '1398/01',
        last: '1405/09',
        expected: 93,
        present: 80,
        pct: 86.0,
        missing: ['1405/07', '1405/04', '1404/12', '1404/09', '1404/02', '1403/11', '1403/06', '1402/10', '1402/03', '1401/08', '1400/12', '1400/01', '1399/05'],
        unit: 'month',
      },
      { source: 'codal', key: 'فخوز', name_fa: 'فولاد خوزستان', first: '1397/03', last: '1405/08', expected: 102, present: 96, pct: 94.1, missing: ['1399/12', '1399/06', '1398/12', '1398/06', '1397/12', '1397/06'], unit: 'month' },
      { source: 'codal', key: 'فولاد', name_fa: 'فولاد مبارکه', first: '1397/01', last: '1405/08', expected: 104, present: 104, pct: 100, missing: [], unit: 'month' },
      { source: 'fx', key: 'free', name_fa: 'دلار آزاد', first: '1390/01/05', last: '1405/09/29', expected: 4610, present: 4598, pct: 99.7, missing: ['1405/06/14', '1404/01/02'], missing_count: 12, unit: 'day' },
    ],
    codal_backfill: [
      { ticker: 'فخوز', name_fa: 'فولاد خوزستان', first: '1397/03', expected: 102, resolved: 96, queued: 6, failed: 0, needs_review: 0, identity: 'confirmed', codal_name: 'فولاد خوزستان' },
      { ticker: 'کگهر', name_fa: 'سنگ آهن گهرزمین', first: '1397/01', expected: 104, resolved: 40, queued: 60, failed: 2, needs_review: 2, identity: 'mismatch', codal_name: 'معدنی و صنعتی گهرزمین' },
      { ticker: 'کچاد', name_fa: 'چادرملو', first: '1397/01', expected: 104, resolved: 0, queued: 104, failed: 0, needs_review: 0, identity: 'unknown', codal_name: null },
    ],
    audit: {
      run_at: '2026-12-20T19:30:00Z',
      refetch: 5,
      checks: [
        { source: 'ime', check: 'reparse', status: 'ok', message_fa: 'بازخوانی 40 پنجره تفاوتی نشان نداد.', counts: { windows: 40, diff_rows: 0 }, samples: [] },
        { source: 'ime', check: 'outliers', status: 'warn', message_fa: '2 معامله دور از میانه.', counts: { outliers: 2 }, samples: [{ date: '1405/09/12', product: 'billet', price: 1410000000 }] },
        { source: 'codal', check: 'identity', status: 'warn', message_fa: 'یک نام شرکت ناهمخوان.', counts: { mismatch: 1 }, samples: [{ ticker: 'کگهر', codal_name: 'معدنی و صنعتی گهرزمین' }] },
        { source: 'fx', check: 'fx_refetch', status: 'skipped', message_fa: 'دسترسی به منبع ممکن نبود.', counts: {}, samples: [], reason: 'offline' },
      ],
    },
  };
}

// ---------------------------------------------------------------- provenance
const PRODUCT_FA: Record<string, string> = { billet: 'شمش', rebar: 'میلگرد', ore: 'سنگ آهن', concentrate: 'کنسانتره', pellet: 'گندله', dri: 'آهن اسفنجی', hrc: 'ورق گرم', scrap: 'قراضه', slab: 'اسلب' };
const SOURCE_FA: Record<string, string> = { ime: 'بورس کالا', codal: 'کدال', bazaar: 'بازار آزاد', global: 'جهانی' };
const BASE: Record<string, number> = { billet: 880e6, rebar: 1010e6, ore: 70e6, concentrate: 160e6, pellet: 200e6, dri: 450e6, hrc: 1300e6, scrap: 380e6, slab: 900e6 };

export function provenance(ref: T.ProvRef): T.Provenance {
  session();
  const ym = ref.ym ?? (ref.day ? ref.day.slice(0, 7) : '1405/08');
  const period = { ym, from: `${ym}/01`, to: `${ym}/30`, day: ref.day ?? null };
  const base = { period, updated_at: '2026-12-20T15:31:02Z', components: [] as T.ProvComponent[], links: [] as T.ProvLink[], ref };
  const p = ref.product ?? 'billet';
  const pfa = PRODUCT_FA[p] ?? p;
  if (ref.kind === 'price' && (ref.source ?? 'ime') === 'ime') {
    const headline = p === 'galvanized' ? 'credit' : 'cash';
    const g = ref.settlement ?? headline;
    const v = Math.round((BASE[p] ?? 500e6) * (g === 'credit' ? 1.027 : 1));
    const other = g === 'cash' ? 'credit' : 'cash';
    const tasvieh = g === 'cash' ? 'نقدی' : g === 'credit' ? 'نقدی / اعتباری' : null;
    return {
      ...base,
      kind: 'price',
      title_fa: `قیمت ${pfa}، بورس کالا، ${ym}`,
      value: v,
      unit: 'rial_per_ton',
      method_fa: `میانگین وزنی معاملات شاخص ${pfa} در ماه (ارزش ÷ تناژ)؛ گروه «${SETTLEMENT_FA[g]}»؛ نوع قرارداد: نقدی`,
      other_group: g === 'unknown' ? null : { settlement: other, settlement_fa: SETTLEMENT_FA[other], price: Math.round((BASE[p] ?? 500e6) * (other === 'credit' ? 1.027 : 1)), qty_total: 24000, count: 3 },
      source: { code: 'ime', name_fa: 'بورس کالا', url: 'https://www.ime.co.ir/' },
      evidence: {
        type: 'ime_trades',
        count: 14,
        shown: 4,
        qty_total: 186000,
        rows: [0, 1, 2, 3].map((i) => ({
          date: `${ym}/${String(5 + i * 6).padStart(2, '0')}`,
          symbol: `${p.toUpperCase()}-${i}`,
          goods_name: `${pfa} 5SP`,
          producer: ['فولاد خوزستان', 'فولاد مبارکه', 'ذوب آهن اصفهان', 'فولاد خراسان'][i],
          contract_type: 'نقدی',
          settlement: tasvieh,
          qty: 60000 - i * 10000,
          price: Math.round(v * (1 + (i - 1.5) * 0.01)),
          value_rial: Math.round(v * (60000 - i * 10000)),
        })),
      },
    };
  }
  if (ref.kind === 'price' || ref.kind === 'codal') {
    const ticker = ref.ticker ?? 'فخوز';
    const rate = BASE[p] ? BASE[p] * 0.97 : 850e6;
    return {
      ...base,
      kind: 'codal',
      title_fa: `فروش ${pfa}، ${ticker}، ${ym} (کدال)`,
      value: rate,
      unit: 'rial_per_ton',
      method_fa: 'مبلغ فروش ÷ مقدار فروش در گزارش فعالیت ماهانه',
      source: { code: 'codal', name_fa: 'کدال', url: 'https://www.codal.ir/' },
      evidence: {
        type: 'codal_letter',
        tracing_no: 1234567,
        title: `گزارش فعالیت ماهانه دوره 1 ماهه منتهی به ${ym}/30`,
        publish_dt: '1405/09/10 18:22',
        url: 'https://www.codal.ir/Reports/Decision.aspx?LetterSerial=mock',
        is_amendment: false,
        rows: [
          { raw_name: 'شمش فولادی - داخلی', product: 'billet', market: 'domestic', sales_qty: 410000, amount: rate * 410000, rate, check_note: null },
          { raw_name: 'شمش فولادی - صادراتی', product: 'billet', market: 'export', sales_qty: 120000, amount: rate * 1.05 * 120000, rate: rate * 1.05, check_note: null },
        ],
      },
      links: [{ label_fa: 'نامه در کدال', url: 'https://www.codal.ir/Reports/Decision.aspx?LetterSerial=mock' }],
    };
  }
  if (ref.kind === 'fx') {
    const free = ref.fx !== 'nima';
    return {
      ...base,
      kind: 'fx',
      title_fa: `دلار ${free ? 'آزاد' : 'نیما'}، ${ref.day ?? ym}`,
      value: free ? 1005000 : 705000,
      unit: 'rial',
      method_fa: ref.day ? 'نرخ پایانی روز در TGJU' : 'میانگین نرخ‌های پایانی روزهای معاملاتی ماه',
      source: { code: 'fx', name_fa: 'TGJU', url: 'https://www.tgju.org/' },
      evidence: { type: 'fx_days', rows: [1, 2, 3, 4, 5].map((d) => ({ date: `${ym}/0${d}`, value: (free ? 1000000 : 700000) + d * 1000 })) },
      links: [{ label_fa: 'صفحهٔ نرخ در TGJU', url: free ? 'https://www.tgju.org/profile/price_dollar_rl' : 'https://www.tgju.org/profile/nima_buy_usd' }],
    };
  }
  if (ref.kind === 'ratio') {
    const b = ref.b ?? 'billet';
    const va = BASE[p] ?? 500e6;
    const vb = BASE[b] ?? 880e6;
    return {
      ...base,
      kind: 'ratio',
      title_fa: `نسبت قیمت ${pfa} به ${PRODUCT_FA[b] ?? b}، ${ym}`,
      value: va / vb,
      unit: 'ratio',
      method_fa: `قیمت ${pfa} ÷ قیمت ${PRODUCT_FA[b] ?? b}`,
      source: { code: ref.source ?? 'ime', name_fa: SOURCE_FA[ref.source ?? 'ime'] ?? '', url: null },
      evidence: { type: 'computed', rows: [] },
      components: [
        { label_fa: `قیمت ${pfa}`, value: va, unit: 'rial_per_ton', role: 'numerator', ref: { kind: 'price', product: p, source: ref.source ?? 'ime', ym } },
        { label_fa: `قیمت ${PRODUCT_FA[b] ?? b}`, value: vb, unit: 'rial_per_ton', role: 'denominator', ref: { kind: 'price', product: b, source: ref.source_b ?? ref.source ?? 'ime', ym } },
      ],
    };
  }
  if (ref.kind === 'margin') {
    return {
      ...base,
      kind: 'margin',
      title_fa: `حاشیهٔ گندله به آهن اسفنجی، ${ym}`,
      value: 92e6,
      unit: 'rial_per_ton',
      method_fa: 'حاشیه = قیمت خروجی − Σ (تن ورودی در هر تن × قیمت ورودی) − انرژی',
      source: { code: ref.source ?? 'ime', name_fa: SOURCE_FA[ref.source ?? 'ime'] ?? '', url: null },
      evidence: { type: 'computed', rows: [] },
      components: [
        { label_fa: 'قیمت آهن اسفنجی', value: 450e6, unit: 'rial_per_ton', role: 'output', ref: { kind: 'price', product: 'dri', source: 'ime', ym } },
        { label_fa: 'گندله × 1.45', value: 200e6, unit: 'rial_per_ton', role: 'input', tons_per_ton: 1.45, ref: { kind: 'price', product: 'pellet', source: 'ime', ym } },
        { label_fa: 'انرژی', value: 68e6, unit: 'rial_per_ton', role: 'energy', ref: null, detail: { gas_m3: 300, gas_rial_per_m3: 160000, elec_kwh: 120, elec_rial_per_kwh: 166000 } },
      ],
    };
  }
  if (ref.kind === 'global') {
    return {
      ...base,
      kind: 'global',
      title_fa: `${ref.series ?? 'iron_ore_62'}، ${ref.day ?? ym}`,
      value: 104.35,
      unit: 'usd_per_ton',
      method_fa: 'ارزیابی روزانهٔ ارائه‌دهنده، از فایل واردشده',
      source: { code: 'global', name_fa: 'پلاتس', url: null },
      period: { ym, from: null, to: null, day: ref.day ?? `${ym}/12` },
      attribution: 'Source: Platts, S&P Global Commodity Insights',
      evidence: {
        type: 'import_file',
        file_name: 'platts_iodex_1405-09.xlsx',
        sha256: '7d1f0c6b3e2a9f84c1d0b5a6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f80912',
        preset: 'platts_excel',
        imported_by: 'ed',
        imported_at: '2026-12-12T07:10:00Z',
        row_ref: 'Sheet1!B14',
        import_id: 3,
        revisions: [],
      },
    };
  }
  throw new ApiError(404, 'برای این مقدار شاهدی ثبت نشده است.');
}

// ---------------------------------------------------------------- global series
const IODEX_SPEC: T.GlobalSpec = { effective_from: '2026-01-02', effective_from_jalali: '1404/10/12', text: '61% Fe fines, CFR Qingdao', fe_pct: 61, moisture_pct: 8, notice_url: 'https://www.spglobal.com/commodityinsights/' };
function inst(id: number, symbol: string, extra: Partial<T.GlobalInstrument> = {}): T.GlobalInstrument {
  return { id, provider: 'platts', provider_fa: 'پلاتس', symbol, bate: 'c', calc_type: 'assessment', currency: 'USD', uom: 'MT', basis: 'CFR', frequency: 'daily', attribution: 'Source: Platts', spec: null, unit: 'usd_per_ton', primary: true, ...extra };
}
const SERIES: T.GlobalSeriesItem[] = [
  {
    code: 'iron_ore_62',
    name_fa: 'سنگ آهن 61٪ (IODEX)',
    name_en: 'Iron ore fines 61% Fe CFR China',
    product: 'ore',
    unit_display: 'دلار بر تن',
    primary: inst(1, 'IODBZ00', { spec: IODEX_SPEC }),
    instruments: [inst(1, 'IODBZ00', { spec: IODEX_SPEC, count: 40 }), inst(2, 'IODBZ00', { bate: 'h', primary: false })],
    latest: { date: '1405/09/26', value: 104.35, unit: 'usd_per_ton', instrument: 1 },
    stale: false,
    chain: true,
  },
  {
    code: 'billet_black_sea',
    name_fa: 'شمش صادراتی دریای سیاه',
    name_en: 'Billet export FOB Black Sea',
    product: 'billet',
    unit_display: 'دلار بر تن',
    primary: inst(3, 'STBLB00', { basis: 'FOB', frequency: 'weekly' }),
    instruments: [inst(3, 'STBLB00', { basis: 'FOB', frequency: 'weekly' })],
    latest: { date: '1405/09/10', value: 452, unit: 'usd_per_ton', instrument: 3 },
    stale: true,
    chain: true,
  },
  { code: 'hrc_china', name_fa: 'ورق گرم صادراتی چین', name_en: 'HRC export FOB China', product: 'hrc', unit_display: 'دلار بر تن', primary: inst(4, 'TS01011'), instruments: [inst(4, 'TS01011')], latest: null, stale: false },
];
export function globalSeriesList(): T.GlobalSeriesItem[] {
  session();
  return clone(SERIES);
}
export function globalSeriesDetail(code: string, p: { instrument?: number; from?: string; to?: string }): T.GlobalSeriesDetail {
  session();
  const s = SERIES.find((x) => x.code === code);
  if (!s) throw new ApiError(404, 'سری یافت نشد.');
  const i = s.instruments.find((x) => x.id === p.instrument) ?? s.primary ?? s.instruments[0];
  const x: string[] = [];
  const values: number[] = [];
  if (s.latest) {
    for (let k = 0; k < 40; k++) {
      const m = 7 + Math.floor(k / 20);
      x.push(`1405/0${m}/${String(1 + (k % 20)).padStart(2, '0')}`);
      values.push(Math.round((98 + Math.sin(k / 4) * 4 + k * 0.1) * 100) / 100);
    }
  }
  return { code, instrument: clone(i), name_fa: s.name_fa, name_en: s.name_en, unit: i.unit, x, values, gdates: x.map(() => ''), breaks: [], corrected: x.slice(5, 6), pending: [], preliminary: [], attribution: i.attribution };
}

// ---------------------------------------------------------------- global imports
const imports: T.GlobalImportRow[] = [
  { id: 3, file_name: 'platts_iodex_1405-09.xlsx', sha256: '7d1f0c6b', preset: 'platts_excel', provider: 'platts', imported_by: 'ed', imported_at: '2026-12-12T07:10:00Z', inserted: 22, unchanged: 0, revised: 1, rejected: 0 },
];
const revisions: T.GlobalRevision[] = [
  { id: 1, series: 'iron_ore_62', instrument: { id: 1, provider: 'platts', symbol: 'IODBZ00', bate: 'c', calc_type: 'assessment' }, date: '1405/09/11', old_value: 103.1, new_value: 103.45, change_pct: 0.34, corrected: true, import_id: 3, recorded_at: '2026-12-12T07:10:00Z', status: 'pending' },
];
function importResult(dry: boolean, preset: string, name: string): T.GlobalImportResult {
  const preview: T.GlobalImportPreviewRow[] = [
    { row_ref: 2, series: 'iron_ore_62', symbol: 'IODBZ00', bate: 'c', date: '1405/09/27', value: 105.1, status: 'new' },
    { row_ref: 3, series: 'iron_ore_62', symbol: 'IODBZ00', bate: 'c', date: '1405/09/26', value: 104.35, status: 'unchanged' },
    { row_ref: 4, series: 'iron_ore_62', symbol: 'IODBZ00', bate: 'c', date: '1405/09/25', value: 104.9, old_value: 104.2, status: 'revised', corrected: true },
    { row_ref: 5, series: null, symbol: 'ZZXQA00', bate: 'c', date: '1405/09/25', value: 77, status: 'rejected', message_fa: 'نماد در فهرست نیست.' },
  ];
  return { import_id: dry ? null : imports.length + 3, dry_run: dry, preset, sha256: `mock${name.length}aa55`, rows: 4, inserted: 1, unchanged: 1, revised: 1, rejected: 1, skipped: 0, unknown_symbols: ['ZZXQA00'], problems: [], preview };
}
export function adminGlobalImport(p: { file: File; preset: string; dry_run: boolean }): T.GlobalImportResult {
  requireEditor();
  if (!p.dry_run && imports.some((i) => i.file_name === p.file.name)) throw new ApiError(409, 'این فایل پیش‌تر وارد شده است.');
  const r = importResult(p.dry_run, p.preset, p.file.name);
  if (!p.dry_run) imports.unshift({ id: r.import_id!, file_name: p.file.name, sha256: r.sha256, preset: p.preset, provider: 'platts', imported_by: session().username, imported_at: new Date().toISOString(), inserted: 1, unchanged: 1, revised: 1, rejected: 1 });
  return r;
}
export function adminGlobalManual(p: T.GlobalManualEntry): T.GlobalImportResult {
  requireEditor();
  if (!p.evidence) throw new ApiError(422, 'فایل شاهد لازم است.');
  const r = importResult(p.dry_run, 'manual', p.evidence.name);
  r.preview = [{ row_ref: 1, series: 'iron_ore_62', symbol: 'IODBZ00', bate: 'c', date: p.date, value: Number(p.value), status: 'new' }];
  Object.assign(r, { rows: 1, inserted: 1, unchanged: 0, revised: 0, rejected: 0, unknown_symbols: [] });
  return r;
}
export function adminGlobalImports(): T.GlobalImportRow[] {
  requireEditor();
  return clone(imports);
}
export function adminGlobalRevisions(status: string): T.GlobalRevision[] {
  requireEditor();
  return clone(revisions.filter((r) => (r.status ?? 'pending') === status));
}
export function adminGlobalDecide(id: number, accept: boolean): T.GlobalRevision {
  requireEditor();
  const r = revisions.find((x) => x.id === id);
  if (!r) throw new ApiError(404, 'بازبینی یافت نشد.');
  if (r.status !== 'pending') throw new ApiError(409, 'دربارهٔ این بازبینی پیش‌تر تصمیم گرفته شده است.');
  r.status = accept ? 'accepted' : 'rejected';
  r.decided_by = session().username;
  return clone(r);
}

// ---------------------------------------------------------------- data admin
const sources: T.DataSourceRow[] = [
  { source: 'ime', name_fa: 'بورس کالا', rows: 101846, first: '1387/01/05', last: '1405/09/29', raw_files: 4120, raw_bytes: 812345678, last_run: { collector: 'ime', status: 'ok', finished_at: '2026-12-20T15:31:02Z', message: null }, auto: true, job: null },
  { source: 'codal', name_fa: 'کدال', rows: 18230, first: '1397/01', last: '1405/08', raw_files: 960, raw_bytes: 140200000, last_run: { collector: 'codal', status: 'ok', finished_at: '2026-12-20T03:10:00Z', message: null }, auto: true, job: null },
  { source: 'fx', name_fa: 'دلار (TGJU)', rows: 9200, first: '1390/01/05', last: '1405/09/29', raw_files: 180, raw_bytes: 22100000, last_run: { collector: 'fx', status: 'ok', finished_at: '2026-12-20T12:00:00Z', message: null }, auto: true, job: null },
  { source: 'global', name_fa: 'قیمت‌های جهانی', rows: 40, first: '1405/07/01', last: '1405/09/26', raw_files: 3, raw_bytes: 210000, last_run: null, auto: false, job: null },
  { source: 'manual', name_fa: 'ورود دستی', rows: 0, first: null, last: null, raw_files: 0, raw_bytes: 0, last_run: null, auto: false, job: null },
];
const jobs: T.DataJob[] = [];
const importedFiles = new Set<string>();
const importLog: T.DataImportRecord[] = [];
/** IME days already stored (by the API or an earlier file): a file for them is only compared. */
const imeDays = new Set<string>(['1405/09/29']);
function findSource(source: string): T.DataSourceRow {
  const s = sources.find((x) => x.source === source);
  if (!s) throw new ApiError(422, 'منبع ناشناخته است.');
  return s;
}
function tickJobs() {
  for (const j of jobs) {
    if (j.status !== 'queued' && j.status !== 'running') continue;
    j.status = 'running';
    const p = j.progress!;
    p.done = Math.min(p.total ?? 0, p.done + 7);
    j.rows = (j.rows ?? 0) + 350;
    if (p.total != null && p.done >= p.total) {
      j.status = 'done';
      j.finished_at = new Date().toISOString();
      j.message = 'پایان یافت.';
      findSource(j.source).job = null;
    } else findSource(j.source).job = j;
  }
}
export function dataSources(): T.DataSourceRow[] {
  requireEditor();
  tickJobs();
  return clone(sources);
}
export function dataSetAuto(source: string, auto: boolean): T.DataSourceRow {
  requireEditor();
  const s = findSource(source);
  if (source === 'manual' && auto) throw new ApiError(422, 'ورود دستی خودکار نمی‌شود.');
  s.auto = auto;
  return clone(s);
}
export function dataReset(source: string, confirm: string): T.DataResetResult {
  requireEditor();
  if (confirm !== source) throw new ApiError(422, 'برای تأیید، نام منبع را دقیق بنویسید.');
  const list = source === 'all' ? sources : [findSource(source)];
  if (list.some((s) => s.job)) throw new ApiError(409, 'یک دریافت دوباره برای این منبع در جریان است؛ ابتدا آن را متوقف کنید.');
  const deleted: Record<string, number> = {};
  for (const s of list) {
    deleted[s.source === 'ime' ? 'ime_trade' : s.source === 'fx' ? 'fx_rate' : s.source === 'global' ? 'mkt_obs' : s.source === 'manual' ? 'price_obs' : 'codal_fact'] = s.rows;
    if (s.raw_files) deleted.raw_document = (deleted.raw_document ?? 0) + s.raw_files;
    Object.assign(s, { rows: 0, first: null, last: null, raw_files: 0, raw_bytes: 0 });
  }
  return { ok: true, backup: `backups/20261221-103000-reset-${source}`, deleted };
}
export function dataRecollect(source: string, from?: string): T.DataJob {
  requireEditor();
  const s = findSource(source);
  if (source === 'manual') throw new ApiError(422, 'ورود دستی منبعی برای دریافت ندارد.');
  if (s.job) throw new ApiError(409, 'برای این منبع یک دریافت در جریان است.');
  const codal = source === 'codal';
  const j: T.DataJob = {
    id: `${source}-20261221-${String(jobs.length + 1).padStart(6, '0')}`,
    source,
    from: from ?? '1400/01',
    status: 'queued',
    progress: { done: 0, total: codal ? 104 : 70, unit: codal ? 'report' : source === 'fx' ? 'day' : 'window' },
    rows: 0,
    started_at: new Date().toISOString(),
    finished_at: null,
    message: codal ? 'تاریخچهٔ کامل کدال چند روز طول می‌کشد؛ هر دور پس از ۲۴ ساعت ادامه می‌یابد.' : null,
    next_try_at: codal ? new Date(Date.now() + 20 * 3600_000).toISOString() : null,
  };
  jobs.unshift(j);
  s.job = j;
  return clone(j);
}
export function dataJobs(): T.DataJob[] {
  requireEditor();
  tickJobs();
  return clone(jobs.slice(0, 20));
}
export function dataCancelJob(id: string): T.DataJob {
  requireEditor();
  const j = jobs.find((x) => x.id === id);
  if (!j) throw new ApiError(404, 'کار یافت نشد.');
  j.status = 'stopped';
  j.finished_at = new Date().toISOString();
  j.message = 'به درخواست کاربر متوقف شد.';
  findSource(j.source).job = null;
  return clone(j);
}
export function dataImports(source?: string): T.DataImportRecord[] {
  requireEditor();
  return clone(importLog.filter((r) => !source || r.source === source));
}
/** IME trade report: the day is in the file name («…1405-09-30.csv»); a stored day is compared, not inserted. */
function imeImport(file: File, dryRun: boolean): T.DataImportResult {
  const m = /(\d{4})-(\d{2})-(\d{2})/.exec(file.name);
  const day = m ? `${m[1]}/${m[2]}/${m[3]}` : '1405/09/30';
  const stored = imeDays.has(day);
  const row = (n: number, product: string, goods: string, producer: string, qty: number, price: number, bench: boolean, status: string) => ({
    row: n, date: day, symbol: `${product.toUpperCase()}-${n}`, goods_name: goods, producer, contract_type: 'نقدی', qty, price_avg: price, category: '1-1-1', product, is_benchmark: bench, status,
  });
  const st = (i: number) => (stored ? (i === 1 ? 'different' : 'equal') : 'new');
  const preview = [
    row(2, 'billet', 'شمش بلوم 5SP', 'فولاد خوزستان', 3000, 934157000, true, st(0)),
    row(3, 'billet', 'شمش بلوم 5SP', 'فولاد نی ریز', 2000, 945275000, true, st(1)),
    row(5, 'rebar', 'میلگرد A3 سایز 12', 'ذوب آهن اصفهان', 1500, 1120000000, false, st(2)),
    row(8, 'pellet', 'گندله', 'گل گهر', 35000, 205000000, true, st(3)),
  ];
  const cmp: T.ImeCompareDay[] = stored
    ? [{
        date: day, group: '1-1', origin: 'api', file_rows: 3, db_rows: 3, equal: 2,
        different: [{ file: { ...preview[1], offered: 2000 }, db: { ...preview[1], price_avg: 940000000, offered: 2000, origin: 'api', report_pk: 991 }, fields: ['price_avg'] }],
        only_in_file: [], only_in_db: [],
      }]
    : [];
  if (!dryRun) {
    imeDays.add(day);
    findSource('ime').rows += stored ? 0 : 4;
  }
  return {
    dry_run: dryRun, source: 'ime', import_id: dryRun ? null : importLog.length + 1,
    file: { name: file.name, sha256: '538785c9f3ca7b52', rows: 9 },
    inserted: stored ? 0 : 4, updated: 0, unchanged: stored ? 3 : 0, skipped: stored ? 6 : 5,
    errors: [], errors_total: 0,
    warnings: ['5 سطر خارج از زنجیره است (کالایی که در زنجیرهٔ آهن و فولاد پایش نمی‌شود، مثل آلومینیوم، مس یا سیمان) و وارد نشد.'],
    preview,
    detected: { layout: 'ime_trade_report', format: 'csv', sheet: null, header_row: 1, columns: {} },
    chain_rows: 4,
    products: { billet: { rows: 2, benchmark_trades: 2, benchmark_tons: 5000 }, rebar: { rows: 1, benchmark_trades: 0, benchmark_tons: 0 }, pellet: { rows: 1, benchmark_trades: 1, benchmark_tons: 35000 } },
    outside_chain: [{ goods_name: 'مس مفتول', rows: 3, reason: 'خارج از زنجیره' }, { goods_name: 'سیمان پرتلند نوع 2', rows: 2, reason: 'خارج از زنجیره' }],
    days: stored
      ? [{ date: day, group: '1-1', action: 'compare', origin: 'api', rows: 3, message_fa: 'این روز پیش‌تر از سامانهٔ بورس کالا جمع‌آوری شده است؛ فایل فقط با داده‌های ذخیره‌شده مقایسه شد و چیزی وارد یا جایگزین نشد.' }, { date: day, group: '1-49', action: 'insert', rows: 1 }]
      : [{ date: day, group: '1-1', action: 'insert', rows: 3 }, { date: day, group: '1-49', action: 'insert', rows: 1 }],
    compare: cmp,
  };
}
function logImport(source: string, file: File, r: T.DataImportResult) {
  importLog.unshift({ id: importLog.length + 1, source, file_name: file.name, sha256: r.file.sha256, layout: r.detected?.layout ?? null, imported_by: session().username, imported_at: new Date().toISOString(), rows: r.file.rows, inserted: r.inserted, updated: r.updated, unchanged: r.unchanged, skipped: r.skipped });
  findSource(source).imports = (findSource(source).imports ?? 0) + 1;
}
export function dataImport(source: string, file: File, dryRun: boolean): T.DataImportResult {
  requireEditor();
  if (!['ime', 'fx', 'codal'].includes(source)) throw new ApiError(422, 'برای این منبع فایل پذیرفته نمی‌شود.');
  if (importedFiles.has(`${source}:${file.name}`)) throw new ApiError(409, `این فایل پیش‌تر وارد شده است (${file.name})؛ چیزی تغییر نکرد.`);
  if (source === 'ime') {
    const r = imeImport(file, dryRun);
    if (!dryRun) {
      importedFiles.add(`${source}:${file.name}`);
      logImport(source, file, r);
    }
    return r;
  }
  const preview: Record<string, unknown>[] =
    source === 'fx'
      ? [1, 2, 3].map((d) => ({ date: `1405/09/0${d}`, free: 1000000 + d * 2500, nima: 705000 }))
      : source === 'codal'
        ? [{ company: 'فخوز', month: '1405/08', product: 'billet', market: 'domestic', tonnage: 410000, amount_rial: 3.6e14, note: '' }]
        : [{ date: '1405/09/12', goods: 'شمش بلوم 5SP', producer: 'فولاد خوزستان', contract: 'نقدی', qty: 60000, price: 880000000 }];
  const res: T.DataImportResult = {
    dry_run: dryRun,
    file: { name: file.name, sha256: 'c0ffee00aa55', rows: preview.length + 1 },
    inserted: preview.length,
    updated: 0,
    unchanged: 0,
    skipped: 1,
    errors: [{ row: preview.length + 2, message_fa: 'تاریخ خوانا نیست.' }],
    preview,
    detected: { layout: `${source}_template`, columns: {} },
  };
  if (!dryRun) {
    importedFiles.add(`${source}:${file.name}`);
    findSource(source).rows += preview.length;
    logImport(source, file, res);
  }
  return res;
}
