// Notes for chain links whose spread uses a price from another source (contract: «Fallback prices
// for chain links») or that have no usable price at all. Product and source names come from /api/meta.
import { Link } from 'react-router-dom';
import type { LinkFallback, MarginFallback } from '../api/types';
import { faDigits } from '../fa';
import { useMe, useProductNames, useSourceNames } from '../lib/meta';

const joinFa = (xs: string[]) => (xs.length <= 1 ? xs.join('') : `${xs.slice(0, -1).join('، ')} و ${xs[xs.length - 1]}`);

/** «قیمت قراضه آهن از «بازار آزاد» گرفته شده است» — one sentence per source; with `months` for the margins page. */
export function useFallbackText(): (fb: (LinkFallback | MarginFallback)[] | undefined) => string | null {
  const product = useProductNames();
  const source = useSourceNames();
  return (fb) => {
    if (!fb || fb.length === 0) return null;
    const bySource = new Map<string, (LinkFallback | MarginFallback)[]>();
    for (const f of fb) bySource.set(f.source, [...(bySource.get(f.source) ?? []), f]);
    const parts = [...bySource].map(([src, items]) => {
      const names = items.map((f) => ('months' in f && f.months != null ? `${product(f.product)} (${faDigits(f.months)} ماه)` : product(f.product)));
      return `قیمت ${joinFa(names)} از «${source(src)}» گرفته شده است`;
    });
    return parts.join('؛ ');
  };
}

export function FallbackNote({ fb, chosen, className = 'note small' }: { fb: (LinkFallback | MarginFallback)[] | undefined; chosen?: string; className?: string }) {
  const text = useFallbackText();
  const source = useSourceNames();
  const t = text(fb);
  if (!t) return null;
  return (
    <p className={className} title={chosen ? `«${source(chosen)}» برای این محصول در ۱۲ ماه گذشته قیمتی ندارد؛ فقط برای محاسبه اختلاف قیمت از منبع دیگر استفاده شده است.` : undefined}>
      {t}
    </p>
  );
}

/** Products without a usable price, named; editors get a link to manual price entry. */
export function MissingText({ missing, when }: { missing: string[]; when: string }) {
  const product = useProductNames();
  const me = useMe();
  return (
    <>
      برای {joinFa(missing.map(product))} در {when} قیمت قابل استفاده‌ای نیست
      {me.data?.role === 'editor' && (
        <>
          {' — '}
          <Link to="/admin/prices">مدیریت داده › قیمت‌های دستی</Link>
        </>
      )}
    </>
  );
}
