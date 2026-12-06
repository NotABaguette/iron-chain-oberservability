import type { ReactNode } from 'react';
import { useId } from 'react';
import { jDate, METHOD_LABEL, REF_LABEL, UNIT_LABEL } from '../fa';
import { useMeta, useMonths } from '../lib/meta';
import { DEFAULT_RANGE_MONTHS, useGlobalParams, useLocalParam } from '../lib/params';
import { addMonths, monthIndex } from '../lib/ym';

export function Segmented<V extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: V;
  options: { value: V; label: string }[];
  onChange: (v: V) => void;
}) {
  return (
    <div className="field">
      <span className="field-label">{label}</span>
      <div className="seg" role="group" aria-label={label}>
        {options.map((o) => (
          <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

export function SelectField({
  label,
  value,
  options,
  onChange,
  disabled,
}: {
  label: string;
  value: string;
  options: { value: string; label: string; disabled?: boolean }[];
  onChange: (v: string) => void;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className="field">
      <label className="field-label" htmlFor={id}>
        {label}
      </label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
        {options.map((o) => (
          <option key={o.value} value={o.value} disabled={o.disabled}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}

const PRESETS = [
  { n: 12, label: '۱۲ ماه' },
  { n: DEFAULT_RANGE_MONTHS, label: '۳ سال' },
  { n: 60, label: '۵ سال' },
  { n: 0, label: 'همه' },
];

/** Quick ranges ending at the latest month; «همه» shows the whole history the API knows. */
function RangePresets() {
  const { params, set } = useGlobalParams();
  const meta = useMeta();
  const min = meta.data?.months.min;
  const max = meta.data?.months.max;
  if (!min || !max) return null;
  const fromFor = (n: number) => (n === 0 ? min : [addMonths(max, -(n - 1)), min].sort()[1]);
  const active = PRESETS.find((p) => params.to === max && params.from === fromFor(p.n));
  return (
    <div className="field">
      <span className="field-label">بازه</span>
      <div className="seg" role="group" aria-label="بازه زمانی سریع">
        {PRESETS.map((p) => (
          <button
            key={p.n}
            type="button"
            aria-pressed={active?.n === p.n}
            title={p.n === 0 ? `از ${jDate(min)}` : undefined}
            onClick={() => set({ from: p.n === DEFAULT_RANGE_MONTHS ? null : fromFor(p.n), to: null })}
          >
            {p.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Number of months between two Jalali months, inclusive. */
export function spanMonths(from?: string, to?: string): number {
  return from && to ? monthIndex(to) - monthIndex(from) + 1 : 0;
}

export type ScaleMode = 'linear' | 'log';

/**
 * Linear / logarithmic y-axis switch kept in the URL (`scale`). With no explicit choice a
 * rial chart over more than five years starts logarithmic, since nominal rial prices grew
 * more than 100× over the history and a linear axis flattens everything before 1400.
 */
export function useScale(autoLog: boolean): [ScaleMode, (v: ScaleMode) => void] {
  const [v, set] = useLocalParam('scale', '');
  const mode: ScaleMode = v === 'log' || v === 'linear' ? v : autoLog ? 'log' : 'linear';
  return [mode, (m) => set(m)];
}

export function ScaleControl({ value, onChange }: { value: ScaleMode; onChange: (v: ScaleMode) => void }) {
  return (
    <Segmented
      label="محور عمودی"
      value={value}
      options={[
        { value: 'linear', label: 'خطی' },
        { value: 'log', label: 'لگاریتمی' },
      ]}
      onChange={onChange}
    />
  );
}

export type GlobalControl = 'unit' | 'source' | 'range' | 'ref' | 'method';

/** One filter row above everything it scopes. Values live in the URL query string. */
export function GlobalControls({ show, children }: { show: GlobalControl[]; children?: ReactNode }) {
  const { params, set } = useGlobalParams();
  const meta = useMeta();
  const months = useMonths();
  const sources = meta.data?.sources ?? [];
  return (
    <div className="controls">
      {show.includes('unit') && (
        <Segmented
          label="واحد"
          value={params.unit}
          options={[
            { value: 'rial', label: UNIT_LABEL.rial },
            { value: 'usd', label: UNIT_LABEL.usd },
          ]}
          onChange={(v) => set({ unit: v })}
        />
      )}
      {show.includes('source') && (
        <Segmented
          label="منبع قیمت"
          value={params.source}
          options={sources.map((s) => ({ value: s.code as typeof params.source, label: s.name_fa }))}
          onChange={(v) => set({ source: v })}
        />
      )}
      {show.includes('range') && months.length > 0 && (
        <>
          <RangePresets />
          <SelectField
            label="از ماه"
            value={params.from ?? months[0]}
            options={months.map((m) => ({ value: m, label: jDate(m), disabled: !!params.to && m > params.to }))}
            onChange={(v) => set({ from: v })}
          />
          <SelectField
            label="تا ماه"
            value={params.to ?? months[months.length - 1]}
            options={months.map((m) => ({ value: m, label: jDate(m), disabled: !!params.from && m < params.from }))}
            onChange={(v) => set({ to: v })}
          />
        </>
      )}
      {show.includes('ref') && (
        <SelectField
          label="شمش مرجع"
          value={params.ref}
          options={Object.entries(REF_LABEL).map(([value, label]) => ({ value, label }))}
          onChange={(v) => set({ ref: v })}
        />
      )}
      {show.includes('method') && (
        <Segmented
          label="روش هزینه انرژی"
          value={params.method}
          options={[
            { value: 'norm', label: METHOD_LABEL.norm },
            { value: 'actual', label: METHOD_LABEL.actual },
          ]}
          onChange={(v) => set({ method: v })}
        />
      )}
      {children}
    </div>
  );
}
