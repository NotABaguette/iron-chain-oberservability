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
