// Chart colours come from the CSS custom properties in styles/global.css, so light/dark
// switching (prefers-color-scheme) re-themes every chart without separate palettes in JS.
import { useMemo, useRef, useSyncExternalStore } from 'react';

export interface ChartTheme {
  dark: boolean;
  font: string;
  text: string;
  text2: string;
  text3: string;
  surface: string;
  grid: string;
  axis: string;
  series: string[];
  band: string;
  bandLine: string;
  good: string;
  critical: string;
  divNeg: string;
  divMid: string;
  divPos: string;
}

const darkQuery = typeof window !== 'undefined' ? window.matchMedia('(prefers-color-scheme: dark)') : null;

function subscribe(cb: () => void) {
  darkQuery?.addEventListener('change', cb);
  return () => darkQuery?.removeEventListener('change', cb);
}

export function readTheme(): ChartTheme {
  const cs = getComputedStyle(document.documentElement);
  const v = (name: string) => cs.getPropertyValue(name).trim();
  return {
    dark: !!darkQuery?.matches,
    font: v('--font') || 'Vazirmatn, sans-serif',
    text: v('--text'),
    text2: v('--text-2'),
    text3: v('--text-3'),
    surface: v('--surface'),
    grid: v('--grid'),
    axis: v('--axis'),
    series: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => v(`--series-${i}`)),
    band: v('--band'),
    bandLine: v('--band-line'),
    good: v('--good'),
    critical: v('--critical'),
    divNeg: v('--div-neg'),
    divMid: v('--div-mid'),
    divPos: v('--div-pos'),
  };
}

export function useChartTheme(): ChartTheme {
  const dark = useSyncExternalStore(subscribe, () => !!darkQuery?.matches, () => false);
  return useMemo(() => readTheme(), [dark]); // eslint-disable-line react-hooks/exhaustive-deps
}

/**
 * Stable categorical slots: a key keeps its colour slot while it stays selected, and a newly
 * added key takes the lowest free slot. Colour follows the entity, never its position.
 */
export function useStableSlots(keys: string[]): Record<string, number> {
  const ref = useRef(new Map<string, number>());
  const map = ref.current;
  for (const k of [...map.keys()]) if (!keys.includes(k)) map.delete(k);
  for (const k of keys) {
    if (map.has(k)) continue;
    const used = new Set(map.values());
    let s = 0;
    while (used.has(s)) s++;
    map.set(k, s);
  }
  return Object.fromEntries(map);
}

/** Interpolate two hex colours. */
export function mix(a: string, b: string, t: number): string {
  const pa = hexToRgb(a);
  const pb = hexToRgb(b);
  if (!pa || !pb) return t < 0.5 ? a : b;
  const c = pa.map((x, i) => Math.round(x + (pb[i] - x) * t));
  return `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
}
function hexToRgb(h: string): [number, number, number] | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(h.trim());
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
export function luminance(color: string): number {
  const m = /rgb\((\d+), (\d+), (\d+)\)/.exec(color);
  const rgb = m ? [Number(m[1]), Number(m[2]), Number(m[3])] : hexToRgb(color) ?? [128, 128, 128];
  const [r, g, b] = rgb.map((x) => {
    const c = x / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
