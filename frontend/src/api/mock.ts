// Mock implementation of docs/api-contract.md. Deterministic, internally consistent data:
// ~60 months of prices anchored to the Codal billet rate, a rising free-market dollar,
// margins built from the same prices and tariffs, and editable admin tables held in memory.
import { ApiError } from './errors';
import type * as T from './types';
import { addMonths, daysInMonth, inRange, monthIndex, monthRange, ymOf } from '../lib/ym';

export * from './mockExtra';

// ---------------------------------------------------------------- utilities
export function delay(): Promise<void> {
  return new Promise((r) => setTimeout(r, 120 + Math.random() * 180));
}

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}
/** Deterministic noise in [-1, 1] for a key. */
function noise(key: string): number {
  let t = hash(key) + 0x6d2b79f5;
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return (((t ^ (t >>> 14)) >>> 0) / 4294967296) * 2 - 1;
}
const round = (v: number, d = 0) => {
  const f = 10 ** d;
  return Math.round(v * f) / f;
};
const clone = <X>(x: X): X => JSON.parse(JSON.stringify(x)) as X;

// ---------------------------------------------------------------- calendar of the mock
const FIRST = '1400/09';
const LAST_COMPLETE = '1405/08';
const CURRENT = '1405/09';
const ALL_MONTHS = monthRange(FIRST, CURRENT); // 61 months
const LAST_DAY = '1405/09/15';
const tOf = (ym: string) => monthIndex(ym) - monthIndex(FIRST);

function tradingDays(ym: string): string[] {
  const out: string[] = [];
  const n = daysInMonth(ym);
  const base = monthIndex(ym) * 31;
  for (let d = 1; d <= n; d++) {
    if ((base + d) % 7 === 6) continue; // a weekly holiday
    const day = `${ym}/${String(d).padStart(2, '0')}`;
    if (day > LAST_DAY) break;
    out.push(day);
  }
  return out;
}
function allDays(ym: string): string[] {
  const out: string[] = [];
  for (let d = 1; d <= daysInMonth(ym); d++) {
    const day = `${ym}/${String(d).padStart(2, '0')}`;
    if (day > LAST_DAY) break;
    out.push(day);
  }
  return out;
}

// ---------------------------------------------------------------- reference data
const PRODUCTS: T.Product[] = [
  { code: 'ore', name_fa: 'سنگ آهن دانه‌بندی', stage: 'ore', sort_order: 10 },
  { code: 'concentrate', name_fa: 'کنسانتره', stage: 'concentrate', sort_order: 20 },
  { code: 'pellet', name_fa: 'گندله', stage: 'pellet', sort_order: 30 },
  { code: 'dri', name_fa: 'آهن اسفنجی', stage: 'dri', sort_order: 40 },
  { code: 'hbi', name_fa: 'آهن اسفنجی بریکت (HBI)', stage: 'dri', sort_order: 45 },
  { code: 'scrap', name_fa: 'قراضه', stage: 'dri', sort_order: 50 },
  { code: 'billet', name_fa: 'شمش (بیلت/بلوم)', stage: 'semi', sort_order: 70 },
  { code: 'slab', name_fa: 'اسلب', stage: 'semi', sort_order: 80 },
  { code: 'rebar', name_fa: 'میلگرد', stage: 'long', sort_order: 90 },
  { code: 'beam', name_fa: 'تیرآهن', stage: 'long', sort_order: 100 },
  { code: 'sections', name_fa: 'ناودانی و نبشی', stage: 'long', sort_order: 110 },
  { code: 'wire_rod', name_fa: 'کلاف (مفتول)', stage: 'long', sort_order: 120 },
  { code: 'hrc', name_fa: 'ورق گرم', stage: 'flat', sort_order: 130 },
  { code: 'crc', name_fa: 'ورق سرد', stage: 'flat', sort_order: 140 },
  { code: 'galvanized', name_fa: 'ورق گالوانیزه', stage: 'flat', sort_order: 150 },
  { code: 'pipe', name_fa: 'لوله و پروفیل', stage: 'flat', sort_order: 160 },
];
const nameOf = (code: string) => PRODUCTS.find((p) => p.code === code)?.name_fa ?? code;

const LINKS: T.ChainLink[] = [
  { code: 'ore_to_concentrate', name_fa: 'تغلیظ', output: 'concentrate', inputs: [{ product: 'ore', tons_per_ton: 1.6 }], gas_m3: 0, elec_kwh: 60 },
  { code: 'concentrate_to_pellet', name_fa: 'گندله‌سازی', output: 'pellet', inputs: [{ product: 'concentrate', tons_per_ton: 1.03 }], gas_m3: 25, elec_kwh: 40 },
  { code: 'pellet_to_dri', name_fa: 'احیا مستقیم', output: 'dri', inputs: [{ product: 'pellet', tons_per_ton: 1.45 }], gas_m3: 300, elec_kwh: 110 },
  { code: 'dri_to_billet', name_fa: 'فولادسازی (شمش)', output: 'billet', inputs: [{ product: 'dri', tons_per_ton: 0.9 }, { product: 'scrap', tons_per_ton: 0.25 }], gas_m3: 30, elec_kwh: 650 },
  { code: 'dri_to_slab', name_fa: 'فولادسازی (اسلب)', output: 'slab', inputs: [{ product: 'dri', tons_per_ton: 0.9 }, { product: 'scrap', tons_per_ton: 0.25 }], gas_m3: 35, elec_kwh: 680 },
  { code: 'billet_to_rebar', name_fa: 'نورد میلگرد', output: 'rebar', inputs: [{ product: 'billet', tons_per_ton: 1.05 }], gas_m3: 40, elec_kwh: 120 },
  { code: 'billet_to_beam', name_fa: 'نورد تیرآهن', output: 'beam', inputs: [{ product: 'billet', tons_per_ton: 1.07 }], gas_m3: 45, elec_kwh: 130 },
  { code: 'billet_to_sections', name_fa: 'نورد مقاطع', output: 'sections', inputs: [{ product: 'billet', tons_per_ton: 1.06 }], gas_m3: 42, elec_kwh: 125 },
  { code: 'billet_to_wire_rod', name_fa: 'نورد کلاف', output: 'wire_rod', inputs: [{ product: 'billet', tons_per_ton: 1.05 }], gas_m3: 40, elec_kwh: 135 },
  { code: 'slab_to_hrc', name_fa: 'نورد گرم', output: 'hrc', inputs: [{ product: 'slab', tons_per_ton: 1.04 }], gas_m3: 45, elec_kwh: 130 },
  { code: 'hrc_to_crc', name_fa: 'نورد سرد', output: 'crc', inputs: [{ product: 'hrc', tons_per_ton: 1.08 }], gas_m3: 15, elec_kwh: 150 },
  { code: 'crc_to_galvanized', name_fa: 'گالوانیزه', output: 'galvanized', inputs: [{ product: 'crc', tons_per_ton: 1.03 }], gas_m3: 20, elec_kwh: 90 },
  { code: 'hrc_to_pipe', name_fa: 'لوله‌سازی', output: 'pipe', inputs: [{ product: 'hrc', tons_per_ton: 1.04 }], gas_m3: 10, elec_kwh: 70 },
];

const COMPANIES: T.Company[] = [
  { ticker: 'فخوز', name_fa: 'فولاد خوزستان', profile: 'integrated' },
  { ticker: 'فولاد', name_fa: 'فولاد مبارکه اصفهان', profile: 'integrated' },
  { ticker: 'ذوب', name_fa: 'ذوب آهن اصفهان', profile: 'integrated' },
  { ticker: 'هرمز', name_fa: 'فولاد هرمزگان جنوب', profile: 'integrated' },
  { ticker: 'کاوه', name_fa: 'فولاد کاوه جنوب کیش', profile: 'integrated' },
  { ticker: 'فخاس', name_fa: 'فولاد خراسان', profile: 'integrated' },
  { ticker: 'کگل', name_fa: 'معدنی و صنعتی گل‌گهر', profile: 'single_step' },
  { ticker: 'کچاد', name_fa: 'معدنی و صنعتی چادرملو', profile: 'single_step' },
  { ticker: 'کنور', name_fa: 'کنور (نمونه)', profile: 'single_step' },
];

const SOURCES: T.Source[] = [
  { code: 'ime', name_fa: 'بورس کالا' },
  { code: 'codal', name_fa: 'کدال' },
  { code: 'bazaar', name_fa: 'بازار آزاد' },
  { code: 'global', name_fa: 'جهانی' },
];

// Price of each product relative to IME billet.
const REL: Record<string, number> = {
  ore: 0.09, concentrate: 0.16, pellet: 0.23, dri: 0.54, hbi: 0.565, scrap: 0.46, billet: 1,
  slab: 1.1, rebar: 1.15, beam: 1.22, sections: 1.19, wire_rod: 1.17, hrc: 1.3, crc: 1.47,
  galvanized: 1.74, pipe: 1.6,
};
const SOURCE_PRODUCTS: Record<string, string[]> = {
  ime: ['ore', 'concentrate', 'pellet', 'dri', 'hbi', 'scrap', 'billet', 'slab', 'rebar', 'beam', 'sections', 'wire_rod', 'hrc', 'crc', 'galvanized'],
  codal: ['concentrate', 'pellet', 'dri', 'billet', 'slab', 'rebar', 'beam', 'hrc', 'crc', 'galvanized'],
  bazaar: ['scrap', 'billet', 'rebar', 'beam', 'sections', 'wire_rod', 'hrc', 'crc', 'galvanized', 'pipe'],
  global: ['ore', 'concentrate', 'pellet', 'scrap', 'billet', 'slab', 'hrc'],
};
// Global benchmarks in USD/t (roughly flat, independent of the rial).
const GLOBAL_USD: Record<string, number> = { ore: 105, concentrate: 118, pellet: 150, scrap: 380, billet: 480, slab: 470, hrc: 540 };

// ---------------------------------------------------------------- core series
function fxFree(ym: string): number {
  const t = tOf(ym);
  if (ym === CURRENT) return 2_940_000;
  const trend = 280_000 * Math.exp((Math.log(10.36) * t) / 59);
  return round(trend * (1 + 0.03 * noise(`fx${ym}`)), -3);
}
function fxNima(ym: string): number {
  const t = tOf(ym);
  if (ym === CURRENT) return 1_971_463;
  return round(fxFree(ym) * (0.86 - 0.19 * (t / 60)) * (1 + 0.01 * noise(`nima${ym}`)), -2);
}
function fxDay(day: string, kind: 'free' | 'nima'): number {
  const ym = ymOf(day);
  const base = kind === 'free' ? fxFree(ym) : fxNima(ym);
  const next = kind === 'free' ? fxFree(addMonths(ym, 1)) : fxNima(addMonths(ym, 1));
  const d = Number(day.slice(8, 10)) / 31;
  return round((base + (next - base) * (d - 0.5) * 0.6) * (1 + 0.006 * noise(`${kind}${day}`)), -3);
}

/** Codal domestic billet rate (Khuzestan Steel), rial/t. */
function codalBilletRate(ym: string): number | null {
  if (ym === LAST_COMPLETE) return 821_402_507;
  if (ym >= CURRENT) return null;
  const t = tOf(ym);
  const usd = 470 - (187 * t) / 59 + 12 * noise(`busd${ym}`);
  return round(fxFree(ym) * usd * 0.985);
}
function codalExportRate(ym: string): number | null {
  if (ym === LAST_COMPLETE) return 753_318_460;
  const d = codalBilletRate(ym);
  if (d == null || tOf(ym) % 11 === 4) return null; // months with no export sales
  return round(d * (0.91 + 0.02 * noise(`exp${ym}`)));
}
function imeBillet(ym: string): number | null {
  const ref = ym === CURRENT ? codalBilletRate(LAST_COMPLETE)! * 1.03 : codalBilletRate(ym);
  return ref == null ? null : ref * (1.02 + 0.015 * noise(`imeb${ym}`));
}

function monthlyPrice(product: string, source: string, ym: string): number | null {
  if (!SOURCE_PRODUCTS[source]?.includes(product)) return null;
  const t = tOf(ym);
  if (t < 0 || ym > CURRENT) return null;
  // gaps that exercise null handling
  if (product === 'hbi' && t < 20) return null;
  if (product === 'sections' && source === 'ime' && t < 12) return null;
  if (product === 'wire_rod' && t % 9 === 3) return null;
  if (source === 'codal' && (t % 17 === 5 || ym === CURRENT)) return null;
  if (source === 'bazaar' && t < 52) return null;
  if (source === 'global' && (t < 30 || t % 7 === 2)) return null;

  if (source === 'global') {
    const usd = GLOBAL_USD[product] * (1 + 0.05 * Math.sin(t / 5) + 0.02 * noise(`g${product}${ym}`));
    return round(usd * fxFree(ym));
  }
  const base = product === 'billet' && source === 'codal' ? codalBilletRate(ym) : imeBillet(ym);
  if (base == null) return null;
  const factor = source === 'codal' ? 0.975 : source === 'bazaar' ? 1.06 : 1;
  const rel = product === 'billet' && source === 'codal' ? 1 : REL[product];
  return round(base * rel * factor * (1 + 0.025 * noise(`${source}${product}${ym}`)));
}
function dailyPrice(product: string, source: string, day: string): number | null {
  const ym = ymOf(day);
  const m = monthlyPrice(product, source, ym);
  if (m == null) return null;
  const d = Number(day.slice(8, 10));
  return round(m * (1 + 0.012 * Math.sin(d / 4 + product.length) + 0.008 * noise(`${source}${product}${day}`)), -3);
}
function monthlyVolume(product: string, ym: string): number | null {
  if (monthlyPrice(product, 'ime', ym) == null) return null;
  const base: Record<string, number> = { ore: 600_000, concentrate: 900_000, pellet: 700_000, dri: 450_000, hbi: 60_000, scrap: 40_000, billet: 1_100_000, slab: 650_000, rebar: 250_000, beam: 90_000, sections: 30_000, wire_rod: 40_000, hrc: 380_000, crc: 110_000, galvanized: 45_000 };
  return round((base[product] ?? 20_000) * (1 + 0.25 * noise(`vol${product}${ym}`)), -2);
}
function refValue(ref: string, ym: string): number | null {
  const d = codalBilletRate(ym);
  switch (ref) {
    case 'codal_export':
      return codalExportRate(ym);
    case 'codal_blend': {
      const e = codalExportRate(ym);
      if (d == null) return null;
      return e == null ? d : round((d * 126 + e * 17) / 143);
    }
    case 'ime_billet':
      return monthlyPrice('billet', 'ime', ym);
    default:
      return d;
  }
}
const REF_NAMES: Record<string, string> = {
  codal_domestic: 'نرخ شمش فولاد خوزستان (کدال، داخلی)',
  codal_export: 'نرخ شمش فولاد خوزستان (کدال، صادراتی)',
  codal_blend: 'نرخ شمش فولاد خوزستان (کدال، میانگین وزنی)',
  ime_billet: 'میانگین شمش بورس کالا',
};

function tariff(carrier: 'gas' | 'elec', ym: string): number {
  const rows = state.tariffs.filter((r) => r.carrier === carrier && r.ym <= ym).sort((a, b) => (a.ym < b.ym ? 1 : -1));
  return rows[0]?.rial_per_unit ?? (carrier === 'gas' ? 12_000 : 6_000);
}

// ---------------------------------------------------------------- mutable admin state
interface State {
  session: T.Me | null;
  links: T.AdminLink[];
  rules: T.MappingRule[];
  tariffs: T.Tariff[];
  ratios: T.OfficialRatioRow[];
  unmapped: T.UnmappedName[];
  national: T.NationalStat[];
  prices: T.ManualPrice[];
  users: T.AdminUser[];
  nextId: number;
}

function initialTariffs(): T.Tariff[] {
  const out: T.Tariff[] = [];
  let id = 1;
  for (let t = 0; t <= 60; t += 6) {
    const ym = addMonths(FIRST, t);
    out.push({ id: id++, carrier: 'gas', ym, rial_per_unit: round(12_000 * Math.exp((Math.log(3.75) * t) / 59), -2), note: 'تعرفه گاز صنایع فولاد (نمونه)' });
    out.push({ id: id++, carrier: 'elec', ym, rial_per_unit: round(6_000 * Math.exp((Math.log(4.2) * t) / 59), -2), note: 'تعرفه برق صنایع انرژی‌بر (نمونه)' });
  }
  return out;
}

function initialRatios(): T.OfficialRatioRow[] {
  return [
    { id: 1, product: 'concentrate', ref_product: 'billet', min_pct: null, max_pct: 17, from: '1402/01', to: null, note: 'کنسانتره ۱۷٪ میانگین شمش بورس' },
    { id: 2, product: 'pellet', ref_product: 'billet', min_pct: null, max_pct: 23, from: '1402/01', to: '1405/03', note: 'دستورالعمل قیمت‌گذاری زنجیره' },
    { id: 3, product: 'pellet', ref_product: 'billet', min_pct: null, max_pct: 23.5, from: '1405/04', to: null, note: 'اصلاحیه ۱۴۰۵' },
    { id: 4, product: 'dri', ref_product: 'billet', min_pct: 53, max_pct: 55, from: '1402/07', to: null, note: null },
    { id: 5, product: 'rebar', ref_product: 'billet', min_pct: 111, max_pct: 120, from: '1403/07', to: null, note: 'میلگرد ۱۱۱ تا ۱۲۰٪ شمش بلوم' },
  ];
}

function initialNational(): T.NationalStat[] {
  const out: T.NationalStat[] = [];
  let id = 1;
  for (const product of ['billet', 'slab', 'rebar', 'hrc']) {
    for (const year of [1404, 1405]) {
      const months = year === 1405 ? 7 : 12;
      for (const measure of ['production', 'import', 'export', 'consumption'] as T.BalanceMeasure[]) {
        let cum = 0;
        for (let month = 1; month <= months; month++) {
          cum += balanceMonthly(product, measure, year, month) ?? 0;
          out.push({ id: id++, product, year, month, measure, cumulative_value: round(cum), status: year === 1405 && month >= 6 ? 'draft' : 'approved', source_note: 'گزارش انجمن تولیدکنندگان فولاد' });
        }
      }
    }
  }
  return out;
}

function initialState(): State {
  return {
    session: null,
    links: LINKS.map((l, i) => ({ ...clone(l), id: i + 1, note: 'پیش‌فرض — نیاز به بازبینی' })),
    rules: [
      { id: 1, source: 'ime', category: '1-1-6', pattern: null, company: null, product: 'billet', market: null, is_benchmark: true, priority: 10, note: 'شمش بلوم ۵SP' },
      { id: 2, source: 'ime', category: '1-1-8', pattern: 'A3', company: null, product: 'rebar', market: null, is_benchmark: true, priority: 10, note: null },
      { id: 3, source: 'codal', category: 'PAS', pattern: 'بلوم|بیلت', company: 'فخوز', product: 'billet', market: null, is_benchmark: true, priority: 100, note: 'نرخ شمش کدال' },
    ],
    tariffs: initialTariffs(),
    ratios: initialRatios(),
    unmapped: [
      { source: 'ime', raw_name: 'شمش فولادی 5SP 125*125', category: '1-1-6', company: null, count: 42, last_seen: '1405/09/12' },
      { source: 'ime', raw_name: 'میلگرد A3 سایز 25-32', category: '1-1-8', company: null, count: 17, last_seen: '1405/09/10' },
      { source: 'ime', raw_name: 'ورق گرم ST37 ضخامت 2-3', category: '1-1-10', company: null, count: 9, last_seen: '1405/09/08' },
      { source: 'ime', raw_name: 'آهن اسفنجی دانه ریز', category: '1-1-4', company: null, count: 4, last_seen: '1405/08/27' },
      { source: 'codal', raw_name: 'شمش بلوم صادراتی', category: null, company: 'فخوز', count: 6, last_seen: '1405/09/04' },
      { source: 'codal', raw_name: 'کلاف گرم نورد', category: null, company: 'فولاد', count: 3, last_seen: '1405/09/05' },
    ],
    national: initialNational(),
    prices: [
      { id: 1, product: 'rebar', source: 'bazaar', date: '1405/09/14', price: 1_010_000_000, currency: 'IRR', basis: 'ex_vat', location: 'تهران', note: null },
      { id: 2, product: 'hrc', source: 'bazaar', date: '1405/09/14', price: 1_150_000_000, currency: 'IRR', basis: 'inc_vat', location: 'تهران', note: null },
      { id: 3, product: 'billet', source: 'global', date: '1405/09/10', price: 478, currency: 'USD', basis: 'ex_vat', location: 'دریای سیاه', note: 'FOB' },
      { id: 4, product: 'ore', source: 'global', date: '1405/09/10', price: 104.5, currency: 'USD', basis: 'ex_vat', location: 'چین', note: 'CFR 62% Fe' },
    ],
    users: [
      { id: 1, username: 'admin', role: 'editor', active: true },
      { id: 2, username: 'analyst', role: 'viewer', active: true },
      { id: 3, username: 'old.user', role: 'viewer', active: false },
    ],
    nextId: 10_000,
  };
}

// `state` is created at the end of the module (after every constant it reads).

const storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> =
  typeof localStorage !== 'undefined'
    ? localStorage
    : (() => {
        const m = new Map<string, string>();
        return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) };
      })();
const SESSION_KEY = 'orechain-mock-session';

function session(): T.Me {
  const raw = storage.getItem(SESSION_KEY);
  if (!raw) throw new ApiError(401, 'وارد نشده‌اید');
  return JSON.parse(raw) as T.Me;
}
function requireEditor() {
  if (session().role !== 'editor') throw new ApiError(403, 'دسترسی فقط برای نقش ویرایشگر');
}

// ---------------------------------------------------------------- session
export function login(body: T.LoginRequest): T.Me {
  if (!body.username.trim() || !body.password) throw new ApiError(401, 'نام کاربری یا رمز عبور نادرست است');
  const role: T.Role = body.username.toLowerCase().startsWith('viewer') ? 'viewer' : 'editor';
  const me = { username: body.username.trim(), role };
  storage.setItem(SESSION_KEY, JSON.stringify(me));
  return me;
}
export function logout(): T.OkResponse {
  storage.removeItem(SESSION_KEY);
  return { ok: true };
}
export function me(): T.Me {
  return session();
}

// ---------------------------------------------------------------- meta
export function meta(): T.Meta {
  session();
  return {
    products: PRODUCTS.map((x) => ({ ...clone(x), ime_settlement: x.code === 'galvanized' ? 'credit' : 'cash' })),
    links: state.links.map(({ code, name_fa, output, inputs, gas_m3, elec_kwh }) => clone({ code, name_fa, output, inputs, gas_m3, elec_kwh })),
    companies: clone(COMPANIES),
    sources: clone(SOURCES),
    freshness: [
      { source: 'ime', name_fa: 'بورس کالا', last_date: '1405/09/14', status: 'ok' },
      { source: 'codal', name_fa: 'کدال', last_date: '1405/09/04', status: 'ok' },
      { source: 'fx', name_fa: 'دلار', last_date: LAST_DAY, status: 'ok' },
      { source: 'bazaar', name_fa: 'بازار آزاد', last_date: '1405/08/20', status: 'stale' },
      { source: 'global', name_fa: 'جهانی', last_date: '1405/07/30', status: 'stale' },
      { source: 'national', name_fa: 'آمار ملی', last_date: null, status: 'empty' },
    ],
    months: { min: FIRST, max: CURRENT },
  };
}

// ---------------------------------------------------------------- overview
function toUnit(v: number | null, unit: string, ym: string): number | null {
  if (v == null) return null;
  return unit === 'usd' ? round(v / fxFree(ym), 1) : v;
}
function officialFor(product: string, ym: string): T.OfficialRatio | null {
  const r = state.ratios.find((o) => o.product === product && o.from <= ym && (o.to == null || o.to >= ym));
  return r ? { min_pct: r.min_pct, max_pct: r.max_pct, ref_product: r.ref_product } : null;
}
const FALLBACK_ORDER = ['ime', 'codal', 'bazaar', 'global'];
/** True when the source has no price at all for the product in the 12 months ending at ym. */
function sourceSilent(product: string, source: string, ym: string): boolean {
  for (let k = 0; k < 12; k++) if (monthlyPrice(product, source, addMonths(ym, -k)) != null) return false;
  return true;
}
/** Price for a chain link (contract: fallback to another source only when the chosen one is silent for 12 months). */
function linkPrice(product: string, source: string, ym: string): { price: number | null; from: string | null } {
  if (!sourceSilent(product, source, ym)) return { price: monthlyPrice(product, source, ym), from: null };
  for (const s of FALLBACK_ORDER) {
    if (s === source) continue;
    const v = monthlyPrice(product, s, ym);
    if (v != null) return { price: v, from: s };
  }
  return { price: null, from: null };
}
function linkMonth(link: T.ChainLink, source: string, method: string, ym: string) {
  const fallback: T.LinkFallback[] = [];
  const missing: string[] = [];
  const get = (product: string) => {
    const r = linkPrice(product, source, ym);
    if (r.price == null) missing.push(product);
    else if (r.from) fallback.push({ product, source: r.from });
    return r.price;
  };
  const out = get(link.output);
  let cost = 0;
  for (const i of link.inputs) {
    const p = get(i.product);
    if (p != null) cost += p * i.tons_per_ton;
  }
  if (out == null || missing.length) return { spread: null, energy: null, margin: null, pct: null, out, fallback: [], missing };
  const spread = out - cost;
  let energy = link.gas_m3 * tariff('gas', ym) + link.elec_kwh * tariff('elec', ym);
  if (method === 'actual') {
    if (tOf(ym) < 24) return { spread, energy: null, margin: null, pct: null, out, fallback, missing };
    energy *= 0.95 + 0.35 * (0.5 + 0.5 * noise(`k${link.code}${ym}`));
  }
  const margin = spread - energy;
  return { spread, energy, margin, pct: (margin / out) * 100, out, fallback, missing };
}

export function overview(p: { source: string; ref: string; method: string; unit: string }): T.Overview {
  session();
  const ym = LAST_COMPLETE;
  const prev = addMonths(ym, -1);
  const refV = refValue(p.ref, ym);
  const nodes: T.OverviewNode[] = PRODUCTS.map((pr) => {
    const price = monthlyPrice(pr.code, p.source, ym);
    const before = monthlyPrice(pr.code, p.source, prev);
    const days = tradingDays(CURRENT);
    const lastDay = days[days.length - 1];
    const week = p.source === 'ime' || p.source === 'bazaar' ? dailyPrice(pr.code, p.source, lastDay) : null;
    return {
      product: pr.code,
      name_fa: pr.name_fa,
      stage: pr.stage,
      price: toUnit(price, p.unit, ym),
      price_ym: price == null ? null : ym,
      change_pct: price != null && before != null ? round((price / before - 1) * 100, 1) : null,
      ratio_to_ref: price != null && refV != null ? round(price / refV, 4) : null,
      official: officialFor(pr.code, ym),
      last_week_price: week == null ? null : p.unit === 'usd' ? round(week / fxDay(lastDay, 'free'), 1) : week,
      last_week_date: week == null ? null : lastDay,
      volume: p.source === 'ime' ? monthlyVolume(pr.code, ym) : null,
    };
  });
  const links: T.OverviewLink[] = state.links.map((l) => {
    const m = linkMonth(l, p.source, p.method, ym);
    const conv = (v: number | null | undefined) => (v == null ? null : p.unit === 'usd' ? round(v / fxFree(ym), 1) : round(v));
    return {
      code: l.code,
      name_fa: l.name_fa,
      output: l.output,
      inputs: clone(l.inputs),
      spread: conv(m.spread),
      energy_cost: conv(m.energy),
      margin: conv(m.margin),
      margin_pct: m.pct == null ? null : round(m.pct, 2),
      ym: m.spread == null ? null : ym,
      fallback: m.spread == null ? [] : m.fallback,
      missing: m.spread == null ? m.missing : [],
    };
  });
  return {
    ym,
    unit: p.unit as T.Unit,
    ref: { code: p.ref as T.RefCode, name_fa: REF_NAMES[p.ref] ?? p.ref, value: toUnit(refV, p.unit, ym), ym },
    fx: { free: fxDay(LAST_DAY, 'free'), nima: fxDay(LAST_DAY, 'nima'), date: LAST_DAY },
    nodes,
    links,
  };
}

// ---------------------------------------------------------------- series
function monthsIn(from?: string, to?: string): string[] {
  return ALL_MONTHS.filter((m) => inRange(m, from, to));
}

// IME settlement groups (contract «IME settlement split»): credit-allowed lots price a little higher,
// and (in this mock) lots carry no «نوع تسویه» before 1401/05.
export const SETTLEMENT_FA: Record<string, string> = { cash: 'پرداخت نقدی', credit: 'با امکان پرداخت اعتباری', unknown: 'نامشخص' };
export const LABELS_FROM = '1401/05'; // synthetic: the mock history is five years long
const headlineOf = (code: string): T.Settlement => (code === 'galvanized' ? 'credit' : 'cash');

export function prices(p: { products: string[]; source: string; unit: string; grain: T.Grain; from?: string; to?: string; settlement?: string }): T.PriceSeriesResponse {
  const base = pricesPlain(p);
  if (p.source !== 'ime') return base;
  const ymOfX = (x: string) => x.slice(0, 7);
  const labelled = (x: string) => ymOfX(x) >= LABELS_FROM;
  const breaks = base.x.some((x) => !labelled(x)) && base.x.some(labelled) ? [{ x: base.x.find(labelled)!, reason_fa: 'پیش از این ماه، «نوع تسویه» در گزارش بورس کالا نیامده است؛ معاملات بدون برچسب جدا نشان داده می‌شوند.' }] : [];
  const group = (s: T.PriceSeries, g: T.Settlement, k: number, headline: boolean, keyed: boolean): T.PriceSeries => ({
    ...s,
    key: keyed ? `${s.key}:${g}` : s.key,
    settlement: g,
    settlement_fa: SETTLEMENT_FA[g],
    headline,
    data: s.data.map((v, i) => {
      const lab = labelled(base.x[i]);
      if (v == null) return null;
      if (g === 'unknown') return lab ? null : v;
      if (!lab) return keyed ? null : v; // headline: unlabelled history stands in, marked by the break
      return round(v * k, base.unit === 'usd' ? 1 : -4);
    }),
    volume: s.volume?.map((v, i) => (v == null ? null : g === 'unknown' ? (labelled(base.x[i]) ? null : v) : round(v * (g === 'cash' ? 0.8 : 0.2), 0))),
  });
  const series =
    p.settlement === 'split'
      ? base.series.flatMap((s) => {
          const h = headlineOf(s.key);
          return (['cash', 'credit', 'unknown'] as T.Settlement[]).map((g) => group(s, g, g === 'credit' ? 1.027 : 1, g === h, true)).filter((x) => x.data.some((v) => v != null));
        })
      : base.series.map((s) => group(s, headlineOf(s.key), headlineOf(s.key) === 'credit' ? 1.027 : 1, true, false));
  return { ...base, series, breaks };
}

function pricesPlain(p: { products: string[]; source: string; unit: string; grain: T.Grain; from?: string; to?: string }): T.PriceSeriesResponse {
  session();
  const months = monthsIn(p.from, p.to);
  if (p.grain === 'month') {
    return {
      x: months,
      unit: p.unit as T.Unit,
      grain: 'month',
      series: p.products.map((code) => ({
        key: code,
        name_fa: nameOf(code),
        data: months.map((ym) => toUnit(monthlyPrice(code, p.source, ym), p.unit, ym)),
        volume: months.map((ym) => (p.source === 'ime' ? monthlyVolume(code, ym) : null)),
      })),
    };
  }
  const days = months.flatMap(tradingDays);
  return {
    x: days,
    unit: p.unit as T.Unit,
    grain: 'day',
    series: p.products.map((code) => ({
      key: code,
      name_fa: nameOf(code),
      data: days.map((d) => {
        const v = dailyPrice(code, p.source, d);
        return v == null ? null : p.unit === 'usd' ? round(v / fxDay(d, 'free'), 1) : v;
      }),
      volume: days.map((d) => {
        const v = p.source === 'ime' ? monthlyVolume(code, ymOf(d)) : null;
        return v == null ? null : round(v / 20, -1);
      }),
    })),
  };
}

export function fx(p: { grain: T.Grain; from?: string; to?: string }): T.FxResponse {
  session();
  const months = monthsIn(p.from, p.to);
  const x = p.grain === 'month' ? months : months.flatMap(allDays);
  const free = x.map((k) => (p.grain === 'month' ? fxFree(k) : fxDay(k, 'free')));
  // a short NIMA outage to exercise gaps
  const nima = x.map((k) => (k >= '1402/03' && k < '1402/04' ? null : p.grain === 'month' ? fxNima(k) : fxDay(k, 'nima')));
  return {
    x,
    series: [
      { key: 'free', name_fa: 'دلار آزاد', data: free },
      { key: 'nima', name_fa: 'نیما', data: nima },
      { key: 'gap_pct', name_fa: 'فاصله آزاد و نیما (٪)', data: x.map((_, i) => (nima[i] == null ? null : round((free[i] / nima[i]! - 1) * 100, 1))) },
    ],
  };
}

// ---------------------------------------------------------------- ratios
export function ratiosRef(p: { source: string; ref: string; products?: string[]; from?: string; to?: string }): T.RatiosRefResponse {
  session();
  const list = p.products && p.products.length ? p.products : PRODUCTS.map((x) => x.code);
  const x = monthsIn(p.from, p.to).filter((m) => m <= LAST_COMPLETE);
  return {
    x,
    ref: { code: p.ref, name_fa: REF_NAMES[p.ref] ?? p.ref },
    series: list.map((code) => ({
      key: code,
      name_fa: nameOf(code),
      data: x.map((ym) => {
        const v = monthlyPrice(code, p.source, ym);
        const r = refValue(p.ref, ym);
        return v == null || r == null ? null : round(v / r, 4);
      }),
    })),
    bands: state.ratios
      .filter((r) => list.includes(r.product))
      .map((r) => ({ product: r.product, ref_product: r.ref_product, min_pct: r.min_pct, max_pct: r.max_pct, from: r.from, to: r.to, note: r.note })),
  };
}

export function ratioMatrix(p: { ym: string; source: string }): T.RatioMatrixResponse {
  session();
  const prods = PRODUCTS.filter((pr) => SOURCE_PRODUCTS[p.source]?.includes(pr.code));
  const v = prods.map((pr) => monthlyPrice(pr.code, p.source, p.ym));
  return {
    ym: p.ym,
    products: prods.map((pr) => ({ code: pr.code, name_fa: pr.name_fa })),
    matrix: v.map((a) => v.map((b) => (a == null || b == null ? null : round(a / b, 4)))),
  };
}

export function ratioPair(p: { a: string; b: string; source_a: string; source_b: string; from?: string; to?: string }): T.RatioPairResponse {
  session();
  const x = monthsIn(p.from, p.to).filter((m) => m <= LAST_COMPLETE);
  return {
    x,
    series: [
      {
        key: 'ratio',
        name_fa: `${nameOf(p.a)} ÷ ${nameOf(p.b)}`,
        data: x.map((ym) => {
          const a = monthlyPrice(p.a, p.source_a, ym);
          const b = monthlyPrice(p.b, p.source_b, ym);
          return a == null || b == null ? null : round(a / b, 4);
        }),
      },
    ],
  };
}

// ---------------------------------------------------------------- margins
function countFallback(rows: { spread: number | null; fallback: T.LinkFallback[] }[]): T.MarginFallback[] {
  const n = new Map<string, T.MarginFallback>();
  for (const r of rows) {
    if (r.spread == null) continue;
    for (const f of r.fallback) {
      const k = `${f.product}|${f.source}`;
      const cur = n.get(k) ?? { product: f.product, source: f.source, months: 0 };
      cur.months++;
      n.set(k, cur);
    }
  }
  return [...n.values()];
}
export function margins(p: { method: string; unit: string; source: string; from?: string; to?: string }): T.MarginsResponse {
  session();
  const x = monthsIn(p.from, p.to).filter((m) => m <= LAST_COMPLETE);
  const conv = (v: number | null | undefined, ym: string) => (v == null ? null : p.unit === 'usd' ? round(v / fxFree(ym), 1) : round(v));
  const links = state.links.map((l) => {
    const rows = x.map((ym) => linkMonth(l, p.source, p.method, ym));
    return {
      code: l.code,
      name_fa: l.name_fa,
      output: l.output,
      spread: rows.map((r, i) => conv(r.spread, x[i])),
      energy: rows.map((r, i) => conv(r.energy, x[i])),
      margin: rows.map((r, i) => conv(r.margin, x[i])),
      margin_pct: rows.map((r) => (r.pct == null ? null : round(r.pct, 2))),
      fallback: countFallback(rows),
    };
  });
  const calibration: T.CalibrationRow[] = [];
  if (p.method === 'actual') {
    for (const c of COMPANIES.filter((c) => c.profile === 'integrated')) {
      for (const ym of x.slice(-6)) {
        const k = round(1.05 + 0.45 * noise(`cal${c.ticker}${ym}`), 2);
        calibration.push({ ticker: c.ticker, name_fa: c.name_fa, ym, k, flag: k < 0.7 || k > 1.4 });
      }
    }
  }
  return {
    x,
    unit: p.unit as T.Unit,
    method: p.method as T.EnergyMethod,
    links,
    calibration,
    caveats:
      p.method === 'actual'
        ? [
            'کدال فقط انرژی خریداری‌شده را نشان می‌دهد؛ برق تولید داخلی نیروگاه‌های اختصاصی دیده نمی‌شود.',
            'برای شرکت‌های یکپارچه، هزینه انرژی به محصول تخصیص داده نمی‌شود: نرخ واقعی هر واحد انرژی روی نُرم اعمال و ضریب کالیبراسیون نشان داده می‌شود.',
            'پیش از ۱۴۰۲/۰۹ گزارش انرژی کدال در قالب قابل خواندن موجود نیست.',
          ]
        : ['نُرم‌های مصرف گاز و برق مقادیر پیش‌فرض صنعت‌اند و باید توسط کارشناس واحدها بازبینی شوند.', 'تعرفه‌ها از جدول تعرفه‌های انرژی (مدیریت داده) خوانده می‌شوند.'],
  };
}

// ---------------------------------------------------------------- balance
const BAL_BASE: Record<string, number> = {
  ore: 4_400_000, concentrate: 4_000_000, pellet: 3_900_000, dri: 2_700_000, hbi: 150_000, scrap: 600_000,
  billet: 1_550_000, slab: 1_000_000, rebar: 1_000_000, beam: 160_000, sections: 120_000, wire_rod: 110_000,
  hrc: 820_000, crc: 260_000, galvanized: 95_000, pipe: 80_000,
};
const NO_NATIONAL = new Set(['hbi', 'sections', 'wire_rod', 'pipe']);
function balanceMonthly(product: string, measure: T.BalanceMeasure, year: number, month: number): number | null {
  if (year === 1405 && month > 8) return null;
  const base = BAL_BASE[product] ?? 50_000;
  const season = 1 + 0.08 * Math.sin(((month - 3) / 12) * 2 * Math.PI) - (month === 1 ? 0.12 : 0);
  const growth = 1 + (year - 1402) * 0.025;
  const prod = base * season * growth * (1 + 0.04 * noise(`bp${product}${year}${month}`));
  const imp = ['hrc', 'crc', 'galvanized', 'scrap'].includes(product) ? prod * 0.05 : prod * 0.004;
  const exp = ['billet', 'slab', 'pellet', 'concentrate', 'dri'].includes(product) ? prod * (0.18 + 0.05 * noise(`be${product}${year}${month}`)) : prod * 0.03;
  switch (measure) {
    case 'production':
      return round(prod);
    case 'import':
      return round(imp);
    case 'export':
      return round(exp);
    case 'consumption':
      return round(prod + imp - exp);
  }
}

export function balance(product: string): T.BalanceResponse {
  session();
  const years = [1402, 1403, 1404, 1405];
  const measures: T.BalanceMeasure[] = ['production', 'import', 'export', 'consumption'];
  const has = !NO_NATIONAL.has(product);
  const monthly: T.BalanceResponse['monthly'] = {};
  const cumulative: T.BalanceResponse['cumulative'] = {};
  if (has) {
    for (const m of measures) {
      monthly[m] = {};
      cumulative[m] = {};
      for (const y of years) {
        const vals = Array.from({ length: 12 }, (_, i) => balanceMonthly(product, m, y, i + 1));
        monthly[m]![String(y)] = vals;
        let c = 0;
        cumulative[m]![String(y)] = vals.map((v) => (v == null ? null : (c += v)));
      }
    }
  }
  const tickers = ['billet', 'slab', 'hrc', 'crc', 'galvanized'].includes(product)
    ? ['فخوز', 'فولاد', 'ذوب', 'هرمز', 'کاوه', 'فخاس']
    : ['concentrate', 'pellet', 'ore'].includes(product)
      ? ['کگل', 'کچاد', 'کنور']
      : [];
  const codal = { production: {} as T.YearMap, sales: {} as T.YearMap, share_pct: {} as T.YearMap, companies: tickers };
  if (tickers.length) {
    for (const y of years.filter((y) => y >= 1403)) {
      const prod = Array.from({ length: 12 }, (_, i) => {
        const n = balanceMonthly(product, 'production', y, i + 1);
        return n == null ? null : round(n * (0.58 + 0.04 * noise(`cs${product}${y}${i}`)));
      });
      codal.production[String(y)] = prod;
      codal.sales[String(y)] = prod.map((v, i) => (v == null ? null : round(v * (0.93 + 0.05 * noise(`sl${y}${i}`)))));
      codal.share_pct[String(y)] = prod.map((v, i) => {
        const n = balanceMonthly(product, 'production', y, i + 1);
        return v == null || n == null || !has ? null : round((v / n) * 100, 1);
      });
    }
  }
  return { product, name_fa: nameOf(product), years, measures, monthly, cumulative, codal, has_national: has };
}

// ---------------------------------------------------------------- codal
export function codalBillet(p: { from?: string; to?: string }): T.CodalBilletResponse {
  session();
  const x = monthsIn(p.from, p.to).filter((m) => m <= LAST_COMPLETE);
  const rows: T.CodalBilletRow[] = x.map((ym) => {
    const t = tOf(ym);
    const d = codalBilletRate(ym);
    const e = codalExportRate(ym);
    const last = ym === LAST_COMPLETE;
    const dq = last ? 126_117 : round(118_000 + 15_000 * noise(`dq${ym}`));
    const eq = e == null ? null : last ? 17_145 : round(16_000 + 8_000 * noise(`eq${ym}`));
    const blend = d == null ? null : e == null || eq == null ? d : round((d * dq + e * eq) / (dq + eq));
    const fxv = fxFree(ym);
    return {
      ym,
      domestic_rate: d,
      domestic_qty: dq,
      export_rate: e,
      export_qty: eq,
      blend_rate: blend,
      usd_free: fxv,
      domestic_rate_usd: d == null ? null : round(d / fxv, 2),
      export_rate_usd: e == null ? null : round(e / fxv, 2),
      blend_rate_usd: blend == null ? null : round(blend / fxv, 2),
      prod_qty: last ? 176_818 : round(165_000 + 20_000 * noise(`pq${ym}`)),
      tracing_no: 1_643_680 - (59 - t) * 1_731,
      url: `https://www.codal.ir/Reports/MonthlyActivity.aspx?LetterSerial=MOCK${1_643_680 - (59 - t) * 1_731}`,
      is_amendment: t % 13 === 7,
    };
  });
  return { x, rows };
}

const COMPANY_PRODUCTS: Record<string, { raw: string; product: string | null; market: string; rel: number; qty: number }[]> = {
  فخوز: [
    { raw: 'بلوم، بیلت', product: 'billet', market: 'domestic', rel: 1, qty: 126_000 },
    { raw: 'بلوم، بیلت', product: 'billet', market: 'export', rel: 0.92, qty: 17_000 },
    { raw: 'اسلب', product: 'slab', market: 'domestic', rel: 1.14, qty: 48_000 },
  ],
  فولاد: [
    { raw: 'اسلب', product: 'slab', market: 'domestic', rel: 1.1, qty: 40_000 },
    { raw: 'ورق گرم', product: 'hrc', market: 'domestic', rel: 1.3, qty: 320_000 },
    { raw: 'ورق سرد', product: 'crc', market: 'domestic', rel: 1.47, qty: 110_000 },
    { raw: 'ورق گالوانیزه و رنگی', product: 'galvanized', market: 'domestic', rel: 1.74, qty: 45_000 },
    { raw: 'ورق گرم صادراتی', product: 'hrc', market: 'export', rel: 1.22, qty: 30_000 },
  ],
  ذوب: [
    { raw: 'میلگرد', product: 'rebar', market: 'domestic', rel: 1.15, qty: 120_000 },
    { raw: 'تیرآهن', product: 'beam', market: 'domestic', rel: 1.22, qty: 60_000 },
    { raw: 'شمش', product: 'billet', market: 'export', rel: 0.93, qty: 50_000 },
    { raw: 'ریل', product: null, market: 'domestic', rel: 1.4, qty: 3_000 },
  ],
  کگل: [
    { raw: 'کنسانتره', product: 'concentrate', market: 'domestic', rel: 0.16, qty: 1_300_000 },
    { raw: 'گندله', product: 'pellet', market: 'domestic', rel: 0.23, qty: 1_150_000 },
  ],
  کچاد: [
    { raw: 'کنسانتره', product: 'concentrate', market: 'domestic', rel: 0.16, qty: 900_000 },
    { raw: 'گندله', product: 'pellet', market: 'domestic', rel: 0.23, qty: 300_000 },
    { raw: 'سنگ آهن دانه‌بندی', product: 'ore', market: 'domestic', rel: 0.09, qty: 200_000 },
  ],
};

export function codalCompany(ticker: string): T.CodalCompanyResponse {
  session();
  const co = COMPANIES.find((c) => c.ticker === ticker);
  if (!co) throw new ApiError(404, 'شرکت یافت نشد');
  const x = monthRange('1404/01', LAST_COMPLETE);
  const prods = COMPANY_PRODUCTS[ticker] ?? [
    { raw: 'شمش', product: 'billet', market: 'domestic', rel: 0.99, qty: 90_000 },
    { raw: 'آهن اسفنجی', product: 'dri', market: 'domestic', rel: 0.54, qty: 30_000 },
  ];
  const integrated = co.profile === 'integrated';
  return {
    ticker,
    name_fa: co.name_fa,
    x,
    products: prods.map((p) => {
      const rate = x.map((ym) => {
        if (p.market === 'export' && tOf(ym) % 11 === 4) return null;
        const b = codalBilletRate(ym);
        return b == null ? null : round(b * p.rel * (1 + 0.02 * noise(`${ticker}${p.raw}${p.market}${ym}`)));
      });
      const sales = x.map((ym, i) => (rate[i] == null ? null : round(p.qty * (1 + 0.15 * noise(`sq${ticker}${p.raw}${p.market}${ym}`)))));
      return {
        raw_name: p.raw,
        product: p.product,
        market: p.market,
        rate,
        sales_qty: sales,
        prod_qty: x.map((ym) => (p.market === 'export' ? null : round(p.qty * 1.08 * (1 + 0.1 * noise(`pq${ticker}${p.raw}${ym}`))))),
        amount: rate.map((r, i) => (r == null || sales[i] == null ? null : round((r * sales[i]!) / 1e6))),
      };
    }),
    energy: (['gas', 'elec'] as const).map((carrier) => {
      const scale = integrated ? 1 : 0.25;
      const qty = x.map((ym) => round((carrier === 'gas' ? 160_000_000 : 520_000_000) * scale * (1 + 0.08 * noise(`eq${ticker}${carrier}${ym}`))));
      const rate = x.map((ym) => round(tariff(carrier, ym) * (1 + 0.05 * noise(`er${ticker}${carrier}${ym}`))));
      return { carrier, qty, rate, amount: qty.map((q, i) => round((q * rate[i]) / 1e6)) };
    }),
    inputs: (integrated
      ? [
          { raw: 'گندله', product: 'pellet', rel: 0.23, qty: 260_000 },
          { raw: 'قراضه آهن', product: 'scrap', rel: 0.46, qty: 35_000 },
          { raw: 'فروآلیاژ', product: null, rel: 2.1, qty: 2_500 },
        ]
      : [{ raw: 'سنگ آهن', product: 'ore', rel: 0.09, qty: 1_800_000 }]
    ).map((i) => {
      const qty = x.map((ym) => round(i.qty * (1 + 0.1 * noise(`iq${ticker}${i.raw}${ym}`))));
      const rate = x.map((ym) => {
        const b = codalBilletRate(ym);
        return b == null ? null : round(b * i.rel * (1 + 0.03 * noise(`ir${ticker}${i.raw}${ym}`)));
      });
      return { raw_name: i.raw, product: i.product, qty, rate, amount: rate.map((r, k) => (r == null ? null : round((r * qty[k]) / 1e6))) };
    }),
  };
}

export function codalLetters(p: { ticker?: string; status?: string }): T.CodalLetter[] {
  session();
  const out: T.CodalLetter[] = [];
  let n = 1_643_680;
  const statuses = ['parsed', 'parsed', 'parsed', 'parsed', 'needs_review', 'parsed', 'deferred', 'parsed', 'failed'];
  for (let k = 0; k < 14; k++) {
    const ym = addMonths(LAST_COMPLETE, -k);
    for (const c of COMPANIES) {
      const status = ym < '1402/09' ? 'deferred' : statuses[hash(c.ticker + ym) % statuses.length];
      const amend = hash(`a${c.ticker}${ym}`) % 11 === 0;
      out.push({
        tracing_no: n,
        ticker: c.ticker,
        title: `گزارش فعالیت ماهانه دوره ۱ ماهه منتهی به ${ym}/${daysInMonth(ym)}${amend ? ' (اصلاحیه)' : ''}`,
        period_end: `${ym}/${daysInMonth(ym)}`,
        publish_dt: `${addMonths(ym, 1)}/0${1 + (hash(c.ticker) % 8)} 1${hash(ym) % 8}:${String(hash(c.ticker + ym) % 60).padStart(2, '0')}:00`,
        is_amendment: amend,
        parse_status: status,
        url: `https://www.codal.ir/Reports/MonthlyActivity.aspx?LetterSerial=MOCK${n}`,
      });
      n -= 37;
    }
  }
  return out.filter((l) => (!p.ticker || l.ticker === p.ticker) && (!p.status || l.parse_status === p.status));
}

// ---------------------------------------------------------------- admin
export function adminLinks(): T.AdminLink[] {
  requireEditor();
  return clone(state.links);
}
export function adminUpdateLink(code: string, body: T.LinkUpdate): T.AdminLink {
  requireEditor();
  const l = state.links.find((x) => x.code === code);
  if (!l) throw new ApiError(404, 'پیوند یافت نشد');
  const { note, ...rest } = clone(body);
  Object.assign(l, rest);
  if (note !== undefined && note !== null) l.note = note;
  return clone(l);
}
export function adminTariffs(): T.Tariff[] {
  requireEditor();
  return clone(state.tariffs).sort((a, b) => (a.ym < b.ym ? 1 : -1));
}
export function adminAddTariff(body: T.TariffCreate): T.Tariff {
  requireEditor();
  const row = { ...body, id: state.nextId++ };
  state.tariffs.push(row);
  return clone(row);
}
export function adminDeleteTariff(id: number): T.OkResponse {
  requireEditor();
  state.tariffs = state.tariffs.filter((t) => t.id !== id);
  return { ok: true };
}
export function adminOfficialRatios(): T.OfficialRatioRow[] {
  requireEditor();
  return clone(state.ratios);
}
export function adminAddOfficialRatio(body: T.OfficialRatioCreate): T.OfficialRatioRow {
  requireEditor();
  const row = { ...body, id: state.nextId++ };
  state.ratios.push(row);
  return clone(row);
}
export function adminDeleteOfficialRatio(id: number): T.OkResponse {
  requireEditor();
  state.ratios = state.ratios.filter((r) => r.id !== id);
  return { ok: true };
}
export function adminUnmapped(source: string): T.UnmappedName[] {
  requireEditor();
  return clone(state.unmapped.filter((u) => !source || u.source === source));
}
/** Same normalisation as the backend: Persian/Arabic digits → Latin, ي/ك unified, half-spaces removed. */
function normName(s: string): string {
  return s
    .replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d)))
    .replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)))
    .replace(/ي/g, 'ی')
    .replace(/ك/g, 'ک')
    .replace(/\u200c/g, '');
}
function ruleMatches(r: T.MappingRuleCreate, u: T.UnmappedName): boolean {
  if (r.source !== u.source) return false;
  if (r.company && r.company !== u.company) return false;
  if (r.category) {
    const c = u.category ?? '';
    if (r.category.endsWith('*') ? !c.startsWith(r.category.slice(0, -1)) : c !== r.category) return false;
  }
  if (r.pattern) {
    try {
      if (!new RegExp(r.pattern, 'i').test(normName(u.raw_name))) return false;
    } catch {
      return false;
    }
  }
  return true;
}
export function adminRules(source?: string): T.MappingRule[] {
  requireEditor();
  return clone(state.rules.filter((r) => !source || r.source === source)).sort((a, b) => a.source.localeCompare(b.source) || b.priority - a.priority || a.id - b.id);
}
export function adminAddRule(body: T.MappingRuleCreate): T.MappingRuleResult {
  requireEditor();
  if (!body.category && !body.pattern) throw new ApiError(422, 'دست‌کم یکی از «دسته» یا «الگو» لازم است.');
  if (body.pattern) {
    try {
      new RegExp(body.pattern);
    } catch (e) {
      throw new ApiError(422, `الگوی عبارت منظم نامعتبر است: ${(e as Error).message}`);
    }
  }
  const id = state.nextId++;
  state.rules.push({ ...clone(body), id });
  const hit = state.unmapped.filter((u) => ruleMatches(body, u));
  state.unmapped = state.unmapped.filter((u) => !hit.includes(u));
  return { id, mapped_rows: hit.reduce((s, u) => s + u.count, 0) };
}
export function adminDeleteRule(id: number): T.MappingRuleDeleteResult {
  requireEditor();
  if (!state.rules.some((r) => r.id === id)) throw new ApiError(404, 'این قاعده وجود ندارد.');
  state.rules = state.rules.filter((r) => r.id !== id);
  return { mapped_rows: 0 };
}
export function adminNationalStats(p: { product?: string; year?: number }): T.NationalStat[] {
  requireEditor();
  return clone(state.national.filter((r) => (!p.product || r.product === p.product) && (!p.year || r.year === Number(p.year))));
}
export function adminSaveNationalStats(rows: T.NationalStatInput[]): T.OkResponse {
  requireEditor();
  for (const r of rows) {
    const ex = state.national.find((n) => n.product === r.product && n.year === r.year && n.month === r.month && n.measure === r.measure);
    if (ex) Object.assign(ex, { cumulative_value: r.cumulative_value, source_note: r.source_note, status: 'draft' });
    else state.national.push({ ...r, id: state.nextId++, status: 'draft' });
  }
  return { ok: true };
}
export function adminApproveNational(ids: number[]): T.OkResponse {
  requireEditor();
  for (const r of state.national) if (ids.includes(r.id)) r.status = 'approved';
  return { ok: true };
}
export function adminUnapproveNational(ids: number[]): T.OkResponse {
  requireEditor();
  for (const r of state.national) if (ids.includes(r.id)) r.status = 'draft';
  return { ok: true };
}
export function adminDeleteNational(id: number): T.OkResponse {
  requireEditor();
  if (!state.national.some((r) => r.id === id)) throw new ApiError(404, 'این ردیف آمار وجود ندارد.');
  state.national = state.national.filter((r) => r.id !== id);
  return { ok: true };
}
export function adminUpload(file: File): T.UploadResult {
  requireEditor();
  if (!/\.(csv|xlsx)$/i.test(file.name)) return { rows: 0, errors: ['فقط فایل ‎.csv یا ‎.xlsx پذیرفته می‌شود'] };
  return { rows: 24, errors: ['ردیف ۷: ماه ۱۳ معتبر نیست', 'ردیف ۱۲: کد محصول «billett» شناخته نشد'] };
}
export function adminPrices(p: { source: string; product?: string }): T.ManualPrice[] {
  requireEditor();
  return clone(state.prices.filter((r) => r.source === p.source && (!p.product || r.product === p.product)));
}
export function adminAddPrices(rows: T.ManualPriceInput[]): T.OkResponse {
  requireEditor();
  for (const r of rows) {
    const ex = state.prices.find((x) => x.product === r.product && x.source === r.source && (x.location ?? '') === (r.location ?? '') && x.date === r.date);
    if (ex) Object.assign(ex, clone(r));
    else state.prices.push({ ...clone(r), id: state.nextId++ });
  }
  return { ok: true };
}
export function adminDeletePrice(id: number): T.OkResponse {
  requireEditor();
  if (!state.prices.some((r) => r.id === id)) throw new ApiError(404, 'این قیمت وجود ندارد.');
  state.prices = state.prices.filter((r) => r.id !== id);
  return { ok: true };
}
export function adminCollectorRuns(limit: number): T.CollectorRun[] {
  requireEditor();
  const out: T.CollectorRun[] = [];
  const collectors = ['ime', 'fx_tgju', 'codal_search', 'codal_report', 'bazaar'];
  for (let i = 0; i < limit; i++) {
    const c = collectors[i % collectors.length];
    const day = 15 - Math.floor(i / collectors.length);
    if (day < 1) break;
    const date = `1405/09/${String(day).padStart(2, '0')}`;
    const failed = c === 'bazaar' && day > 6 ? true : hash(`${c}${day}`) % 13 === 0;
    out.push({
      id: 1000 - i,
      collector: c,
      window: c === 'ime' ? `1405/09/${String(Math.max(1, day - 1)).padStart(2, '0')}-${date}` : date,
      status: failed ? 'failed' : 'ok',
      rows: failed ? 0 : 20 + (hash(c + date) % 400),
      error: failed ? (c === 'bazaar' ? 'ساختار صفحه تغییر کرده است' : 'Timeout after 30s') : null,
      started_at: `${date} 0${2 + (i % 5)}:00:00`,
      finished_at: `${date} 0${2 + (i % 5)}:0${1 + (hash(c) % 8)}:12`,
    });
  }
  return out;
}
export function adminUsers(): T.AdminUser[] {
  requireEditor();
  return clone(state.users);
}
export function adminAddUser(body: T.UserCreate): T.AdminUser {
  requireEditor();
  if (state.users.some((u) => u.username === body.username)) throw new ApiError(409, 'این نام کاربری وجود دارد');
  const u = { id: state.nextId++, username: body.username, role: body.role, active: true };
  state.users.push(u);
  return clone(u);
}
export function adminUpdateUser(id: number, body: T.UserUpdate): T.AdminUser {
  requireEditor();
  const u = state.users.find((x) => x.id === id);
  if (!u) throw new ApiError(404, 'کاربر یافت نشد');
  u.role = body.role;
  u.active = body.active;
  return clone(u);
}

// Created last so that every constant used by initialState() is already initialised.
const state: State = initialState();
