// Small helpers for Jalali "YYYY/MM" and "YYYY/MM/DD" strings as delivered by the API.
// No calendar conversion happens in the frontend.

export function parseYm(ym: string): [number, number] {
  const [y, m] = ym.split('/').map(Number);
  return [y, m];
}

export function fmtYm(y: number, m: number): string {
  return `${y}/${String(m).padStart(2, '0')}`;
}

export function addMonths(ym: string, n: number): string {
  const [y, m] = parseYm(ym);
  const idx = y * 12 + (m - 1) + n;
  return fmtYm(Math.floor(idx / 12), (idx % 12) + 1);
}

export function monthIndex(ym: string): number {
  const [y, m] = parseYm(ym);
  return y * 12 + (m - 1);
}

/** Inclusive list of months from a to b. */
export function monthRange(a: string, b: string): string[] {
  const out: string[] = [];
  const n = monthIndex(b) - monthIndex(a);
  for (let i = 0; i <= n; i++) out.push(addMonths(a, i));
  return out;
}

/** Days in a Jalali month (Esfand taken as 29; the API supplies real dates). */
export function daysInMonth(ym: string): number {
  const [, m] = parseYm(ym);
  return m <= 6 ? 31 : m <= 11 ? 30 : 29;
}

export function ymOf(dateOrYm: string): string {
  return dateOrYm.slice(0, 7);
}

/** Compare two Jalali strings of the same shape (lexicographic works because they are zero-padded). */
export function inRange(x: string, from?: string | null, to?: string | null): boolean {
  const k = ymOf(x);
  if (from && k < from) return false;
  if (to && k > to) return false;
  return true;
}

/**
 * Day number of a Jalali date "YYYY/MM/DD" (days since 1300/01/01), for day differences only.
 * Leap years follow the 33-year arithmetic rule ((25y + 11) mod 33 < 8), which matches the
 * official calendar for the years this app shows (1343–1472).
 */
export function jDayNumber(day: string): number {
  const [y, m, d] = day.split('/').map(Number);
  let n = 0;
  for (let yy = 1300; yy < y; yy++) n += isJalaliLeap(yy) ? 366 : 365;
  n += m <= 7 ? (m - 1) * 31 : 186 + (m - 7) * 30;
  return n + (d || 1) - 1;
}

export function isJalaliLeap(y: number): boolean {
  return (((25 * y + 11) % 33) + 33) % 33 < 8;
}

/** Whole days from Jalali day `a` to Jalali day `b` (b − a); a month "YYYY/MM" counts as its first day. */
export function jDaysBetween(a: string, b: string): number {
  const norm = (s: string) => (s.length === 7 ? `${s}/01` : s);
  return jDayNumber(norm(b)) - jDayNumber(norm(a));
}
