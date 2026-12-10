import type { ReactNode } from 'react';

export interface Column<R> {
  key: string;
  label: ReactNode;
  numeric?: boolean;
  sticky?: boolean;
  /** Keep the column visible at the inline end (left in RTL) while the table scrolls: actions and links. */
  stickyEnd?: boolean;
  render: (row: R, index: number) => ReactNode;
  /** Plain value for CSV export (raw numbers, Latin digits). Omit to leave the column out. */
  csv?: (row: R, index: number) => string | number | null | undefined;
  csvLabel?: string;
}

interface Props<R> {
  columns: Column<R>[];
  rows: R[];
  rowKey: (row: R, index: number) => string;
  caption?: string;
  tall?: boolean;
  rowClass?: (row: R) => string | undefined;
  csvName?: string;
}

export function DataTable<R>({ columns, rows, rowKey, caption, tall, rowClass, csvName }: Props<R>) {
  return (
    <div>
      {csvName && (
        <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 6 }}>
          <button className="btn small" onClick={() => downloadCsv(csvName, columns, rows)}>
            دریافت CSV
          </button>
        </div>
      )}
      <div className={`table-wrap${tall ? ' tall' : ''}`} tabIndex={0} role="region" aria-label={caption ?? 'جدول داده'}>
        <table className="data">
          {caption && <caption className="sr-only">{caption}</caption>}
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c.key} scope="col" className={cellClass(c)}>
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={rowKey(r, i)} className={rowClass?.(r)}>
                {columns.map((c) => (
                  <td key={c.key} className={cellClass(c)}>
                    {c.render(r, i)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function cellClass<R>(c: Column<R>): string | undefined {
  return [c.numeric ? 'n' : '', c.sticky ? 'sticky-col' : '', c.stickyEnd ? 'sticky-end' : ''].join(' ').trim() || undefined;
}

export function downloadCsv<R>(name: string, columns: Column<R>[], rows: R[]) {
  const cols = columns.filter((c) => c.csv);
  const esc = (v: unknown) => {
    const s = v == null ? '' : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [cols.map((c) => esc(c.csvLabel ?? (typeof c.label === 'string' ? c.label : c.key))).join(',')];
  rows.forEach((r, i) => lines.push(cols.map((c) => esc(c.csv!(r, i))).join(',')));
  // BOM so Excel opens Persian headers as UTF-8
  const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name.endsWith('.csv') ? name : `${name}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
