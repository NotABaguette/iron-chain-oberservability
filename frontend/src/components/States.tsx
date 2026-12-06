import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { UseQueryResult } from '@tanstack/react-query';
import { ApiError } from '../api/client';

export function Loading({ text = 'در حال بارگذاری…' }: { text?: string }) {
  return (
    <div className="state" role="status" aria-live="polite">
      <div className="spinner" aria-hidden="true" />
      <span>{text}</span>
    </div>
  );
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 403) return 'برای این بخش دسترسی ندارید (نیاز به نقش ویرایشگر).';
    if (e.status === 0) return e.message;
    return `${e.message} (کد ${e.status})`;
  }
  return e instanceof Error ? e.message : String(e);
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <div className="state error" role="alert">
      <span className="state-title">دریافت داده ناموفق بود</span>
      <span>{errorText(error)}</span>
      {retry && (
        <button className="btn small" onClick={retry}>
          تلاش دوباره
        </button>
      )}
    </div>
  );
}

/** Empty data is the normal first-run state: say what is missing and where to fix it. */
export function Empty({ title, hint, to, toLabel }: { title: string; hint?: ReactNode; to?: string; toLabel?: string }) {
  return (
    <div className="state">
      <span className="state-title">{title}</span>
      {hint && <span>{hint}</span>}
      {to && (
        <Link className="btn small" to={to}>
          {toLabel ?? 'رفتن به مدیریت داده'}
        </Link>
      )}
    </div>
  );
}

interface QProps<D> {
  q: UseQueryResult<D>;
  isEmpty?: (d: D) => boolean;
  empty?: ReactNode;
  children: (d: D) => ReactNode;
}

/** Loading / error / empty / data, holding the previous render (dimmed) while refetching. */
export function Q<D>({ q, isEmpty, empty, children }: QProps<D>) {
  if (q.isPending) return <Loading />;
  if (q.isError && q.data === undefined) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const d = q.data as D;
  if (isEmpty?.(d)) return <>{empty ?? <Empty title="داده‌ای برای نمایش نیست" />}</>;
  return (
    <div className={q.isPlaceholderData ? 'refetching' : undefined} aria-busy={q.isFetching}>
      {children(d)}
    </div>
  );
}

export const allNull = (arrs: (number | null)[][]) => arrs.every((a) => a.every((v) => v == null));
