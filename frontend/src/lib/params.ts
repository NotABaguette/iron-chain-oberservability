// Global controls kept in the URL query string so views are shareable and survive reloads.
import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import type { EnergyMethod, RefCode, SourceCode, Unit } from '../api/types';
import { addMonths } from './ym';
import { useMeta } from './meta';

export const GLOBAL_KEYS = ['unit', 'source', 'from', 'to', 'ref', 'method'] as const;
export type GlobalKey = (typeof GLOBAL_KEYS)[number];

export interface GlobalParams {
  unit: Unit;
  source: SourceCode;
  from: string | undefined;
  to: string | undefined;
  ref: RefCode;
  method: EnergyMethod;
}

export const DEFAULT_RANGE_MONTHS = 36;

export function useGlobalParams() {
  const [sp, setSp] = useSearchParams();
  const meta = useMeta();
  const max = meta.data?.months.max;
  const min = meta.data?.months.min;

  const params: GlobalParams = useMemo(() => {
    const defFrom = max ? maxOf(addMonths(max, -(DEFAULT_RANGE_MONTHS - 1)), min) : undefined;
    return {
      unit: (sp.get('unit') as Unit) || 'rial',
      source: (sp.get('source') as SourceCode) || 'ime',
      from: sp.get('from') || defFrom,
      to: sp.get('to') || max,
      ref: (sp.get('ref') as RefCode) || 'codal_domestic',
      method: (sp.get('method') as EnergyMethod) || 'norm',
    };
  }, [sp, max, min]);

  const set = useCallback(
    (patch: Record<string, string | null | undefined>) => {
      setSp(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const [k, v] of Object.entries(patch)) {
            if (v == null || v === '') next.delete(k);
            else next.set(k, v);
          }
          return next;
        },
        { replace: true },
      );
    },
    [setSp],
  );

  return { params, set, search: sp };
}

function maxOf(a: string, b: string | undefined) {
  return b && b > a ? b : a;
}

/** Query string carrying only the global keys, for navigation links. */
export function globalSearch(sp: URLSearchParams): string {
  const out = new URLSearchParams();
  for (const k of GLOBAL_KEYS) {
    const v = sp.get(k);
    if (v) out.set(k, v);
  }
  const s = out.toString();
  return s ? `?${s}` : '';
}

/** A page-local query parameter (e.g. selected products, tab). */
export function useLocalParam(key: string, fallback: string) {
  const [sp, setSp] = useSearchParams();
  const value = sp.get(key) ?? fallback;
  const set = useCallback(
    (v: string | null) =>
      setSp(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (v == null || v === '') next.delete(key);
          else next.set(key, v);
          return next;
        },
        { replace: true },
      ),
    [key, setSp],
  );
  return [value, set] as const;
}
