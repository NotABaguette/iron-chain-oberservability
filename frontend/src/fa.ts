// Persian labels and number/date formatting used everywhere.
//
// Number conventions (one rule each, applied app-wide):
//  - Per-ton rial values (prices, spreads, energy cost, margins) and rial amounts are shown in
//    «میلیون ریال» with one decimal below 1,000 million and none above; the unit is always shown.
//  - USD per ton: one decimal below 1,000, none above.
//  - Exchange rates (rial per dollar) are shown in whole rial.
//  - Ratios are percentages with one decimal.
//  - Tonnages are whole tons with thousands separators.

import type { Num, Unit } from './api/types';

const nf = (min: number, max: number) => new Intl.NumberFormat('fa-IR', { minimumFractionDigits: min, maximumFractionDigits: max });
const NF0 = nf(0, 0);
const NF1 = nf(1, 1);
const NF01 = nf(0, 1);
const NF2 = nf(0, 2);

export const DASH = '—';

export function faDigits(s: string | number): string {
  return String(s).replace(/[0-9]/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
}

export function num(v: Num | undefined, digits = 0): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  return digits === 0 ? NF0.format(v) : digits === 1 ? NF01.format(v) : NF2.format(v);
}

/** Rial (per ton or total) → million rial number, formatted, without unit. */
export function millionRial(v: Num | undefined): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  const m = v / 1e6;
  return Math.abs(m) >= 1000 ? NF0.format(m) : NF1.format(m);
}

export function usd(v: Num | undefined): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  return Math.abs(v) >= 1000 ? NF0.format(v) : NF01.format(v);
}

/** A per-ton money value in the chosen unit, number only. */
export function money(v: Num | undefined, unit: Unit | string): string {
  return unit === 'usd' ? usd(v) : millionRial(v);
}

/** Unit label for a per-ton money value. */
export function moneyUnit(unit: Unit | string, perTon = true): string {
  const base = unit === 'usd' ? 'دلار' : 'میلیون ریال';
  return perTon ? `${base}/تن` : base;
}

export function moneyWithUnit(v: Num | undefined, unit: Unit | string, perTon = true): string {
  if (v == null) return DASH;
  return `${money(v, unit)} ${moneyUnit(unit, perTon)}`;
}

/** Value in chart axis units: rial values are plotted in million rial. */
export function toPlot(v: Num | undefined, unit: Unit | string): Num {
  if (v == null) return null;
  return unit === 'usd' ? v : v / 1e6;
}

export function rial(v: Num | undefined): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  return NF0.format(v);
}

/** Fraction (0.231) → "۲۳٫۱٪". */
export function pctFrac(v: Num | undefined): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  return `${NF1.format(v * 100)}٪`;
}

/** Percent value (3.1) → "۳٫۱٪". */
export function pct(v: Num | undefined, signed = false): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  const s = `${NF1.format(Math.abs(v))}٪`;
  if (!signed) return v < 0 ? `−${s}` : s;
  return v > 0 ? `+${s}` : v < 0 ? `−${s}` : s;
}

export function tons(v: Num | undefined): string {
  return v == null ? DASH : NF0.format(v);
}

export function ratioNum(v: Num | undefined): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  return nf(2, 2).format(v);
}

export const MONTHS_FA = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند'];

/** "1405/08" → "آبان ۱۴۰۵"; "1405/08/30" → "۳۰ آبان ۱۴۰۵". */
export function jDate(s: string | null | undefined): string {
  if (!s) return DASH;
  const [y, m, d] = s.split('/');
  const name = MONTHS_FA[Number(m) - 1] ?? m;
  return d ? `${faDigits(Number(d))} ${name} ${faDigits(y)}` : `${name} ${faDigits(y)}`;
}

/** Compact axis label: "1405/08" → "۱۴۰۵/۰۸". */
export function jShort(s: string): string {
  return faDigits(s);
}

export const UNIT_LABEL: Record<string, string> = { rial: 'ریال', usd: 'دلار آزاد' };
export const GRAIN_LABEL: Record<string, string> = { month: 'ماهانه', day: 'روزانه' };
export const METHOD_LABEL: Record<string, string> = { norm: 'نُرم × تعرفه', actual: 'واقعی کدال' };
export const REF_LABEL: Record<string, string> = {
  codal_domestic: 'شمش فخوز — داخلی (کدال)',
  codal_export: 'شمش فخوز — صادراتی (کدال)',
  codal_blend: 'شمش فخوز — میانگین وزنی',
  ime_billet: 'شمش — میانگین بورس کالا',
};
export const MEASURE_LABEL: Record<string, string> = {
  production: 'تولید',
  import: 'واردات',
  export: 'صادرات',
  consumption: 'مصرف ظاهری',
};
export const MARKET_LABEL: Record<string, string> = { domestic: 'داخلی', export: 'صادراتی' };
export const CARRIER_LABEL: Record<string, string> = { gas: 'گاز', elec: 'برق', water: 'آب', other: 'سایر' };
/** Tariff units (admin tariffs, norms): gas per m³, electricity per kWh. */
export const CARRIER_UNIT: Record<string, string> = { gas: 'مترمکعب', elec: 'کیلووات‌ساعت' };
/** Codal energy table units: electricity in MWh, gas and water in m³. */
export const CODAL_CARRIER_UNIT: Record<string, string> = { gas: 'مترمکعب', elec: 'مگاوات‌ساعت', water: 'مترمکعب' };
export const CURRENCY_LABEL: Record<string, string> = { IRR: 'ریال', USD: 'دلار' };
export const BASIS_LABEL: Record<string, string> = { ex_vat: 'بدون ارزش افزوده', inc_vat: 'با ارزش افزوده' };
export const RULE_MARKET_LABEL: Record<string, string> = { domestic: 'داخلی', export: 'صادراتی', other: 'سایر' };
export const RULE_SOURCE_LABEL: Record<string, string> = { ime: 'بورس کالا', codal: 'کدال', bazaar: 'بازار آزاد' };
export const PARSE_STATUS_LABEL: Record<string, string> = {
  pending: 'در صف خواندن',
  parsed: 'خوانده شد',
  needs_review: 'نیاز به بازبینی',
  failed: 'خطا',
  deferred: 'به تعویق (قالب قدیمی)',
};
export const STATUS_LABEL: Record<string, string> = { ok: 'به‌روز', stale: 'عقب‌افتاده', empty: 'بدون داده', failed: 'ناموفق', running: 'در حال اجرا', draft: 'پیش‌نویس', approved: 'تأییدشده' };
export const ROLE_LABEL: Record<string, string> = { editor: 'ویرایشگر', viewer: 'بیننده' };
