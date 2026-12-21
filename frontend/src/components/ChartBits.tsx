import type { Product } from '../api/types';

/** HTML legend: always present for two or more series; identity never by colour alone. */
export function Legend({
  items,
  kind = 'line',
  always = false,
}: {
  items: { key: string; name: string; color: string; dashed?: boolean; dotted?: boolean }[];
  kind?: 'line' | 'box';
  /** Show even a single entry (when its name carries information, e.g. the settlement group). */
  always?: boolean;
}) {
  if (items.length < (always ? 1 : 2)) return null;
  return (
    <div className="chart-legend" aria-hidden="true">
      {items.map((i) => (
        <span key={i.key} className="key">
          <span
            className={`${kind}${i.dashed || i.dotted ? ' patterned' : ''}`}
            style={
              i.dotted
                ? { background: `repeating-linear-gradient(90deg, ${i.color} 0 2px, transparent 2px 5px)` }
                : i.dashed
                  ? { background: `repeating-linear-gradient(90deg, ${i.color} 0 6px, transparent 6px 9px)` }
                  : { background: i.color }
            }
          />
          {i.name}
        </span>
      ))}
    </div>
  );
}

export const MAX_SERIES = 8;

/** Multi-select of products as toggle chips; the chip swatch shows the series colour. */
export function ProductChips({
  products,
  selected,
  onChange,
  colors,
  max = MAX_SERIES,
  available,
}: {
  products: Product[];
  selected: string[];
  onChange: (codes: string[]) => void;
  colors: Record<string, string>;
  max?: number;
  available?: Set<string>;
}) {
  return (
    <div className="field" style={{ flexBasis: '100%' }}>
      <span className="field-label">
        محصولات (حداکثر {new Intl.NumberFormat('fa-IR').format(max)})
      </span>
      <div className="chips" role="group" aria-label="انتخاب محصولات">
        {products.map((p) => {
          const on = selected.includes(p.code);
          const full = !on && selected.length >= max;
          return (
            <button
              key={p.code}
              type="button"
              className="chip"
              aria-pressed={on}
              disabled={full}
              title={available && !available.has(p.code) ? 'این منبع برای این محصول داده ندارد' : undefined}
              onClick={() => onChange(on ? selected.filter((c) => c !== p.code) : [...selected, p.code])}
            >
              {on && <span className="swatch" style={{ background: colors[p.code] }} aria-hidden="true" />}
              {p.name_fa}
            </button>
          );
        })}
      </div>
    </div>
  );
}
