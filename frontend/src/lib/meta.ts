import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { getMe, getMeta, ApiError } from '../api/client';
import type { Me } from '../api/types';
import { monthRange } from './ym';

export function useMeta() {
  return useQuery({ queryKey: ['meta'], queryFn: getMeta, staleTime: 5 * 60_000 });
}

/** Current user, or null when the API answers 401. */
export function useMe() {
  return useQuery<Me | null>({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await getMe();
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: Infinity,
    retry: false,
  });
}

export function useProductNames(): (code: string) => string {
  const meta = useMeta();
  return (code: string) => meta.data?.products.find((p) => p.code === code)?.name_fa ?? code;
}

export function useMonths(): string[] {
  const meta = useMeta();
  return meta.data ? monthRange(meta.data.months.min, meta.data.months.max) : [];
}

export const keep = { placeholderData: keepPreviousData } as const;
