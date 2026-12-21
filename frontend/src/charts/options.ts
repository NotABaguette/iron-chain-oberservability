// Option builders shared by every chart: one y-axis, thin 2px lines, recessive grid,
// crosshair tooltip, Persian digits, time axis left-to-right (oldest on the left).
import type { Num } from '../api/types';
import { DASH, jDate, jShort } from '../fa';
import type { ChartTheme } from './theme';
import type { ChartOption } from './EChart';

export interface SeriesSpec {
  key: string;
  name: string;
  /** Shorter text for the end label (default: `name`, which the tooltip always shows). */
  endName?: string;
  data: Num[];
  color: string;
  type?: 'line' | 'bar';
  stack?: string;
  dashed?: boolean;
  dotted?: boolean;
  markArea?: unknown;
  markLine?: unknown;
}

export interface LineOpts {
  theme: ChartTheme;
  x: string[];
  series: SeriesSpec[];
  yFormat: (v: number) => string;
  valueFormat: (v: Num) => string;
  xLabel?: (x: string) => string;
  xTooltip?: (x: string) => string;
  endLabels?: boolean;
  zoom?: boolean;
  zeroBased?: boolean;
  yMin?: number;
  yMax?: number;
  height?: number;
  /** Logarithmic y-axis (for rial series spanning 100× nominal growth). Non-positive values become gaps. */
  logScale?: boolean;
  /** Join points across nulls (daily trade series: a product does not trade every day). */
  connectNulls?: boolean;
}

function escapeHtml(s: string) {
  return s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);
}

export function lineOption(o: LineOpts): ChartOption {
  const { theme } = o;
  const xLabel = o.xLabel ?? jShort;
  const xTooltip = o.xTooltip ?? jDate;
  const anyBar = o.series.some((s) => s.type === 'bar');
  const endLabels = o.endLabels && o.series.length <= 4 && !anyBar;
  const log = !!o.logScale && !anyBar;
  const plotData = (d: Num[]) => (log ? d.map((v) => (v != null && v > 0 ? v : null)) : d);
  return {
    animation: false,
    textStyle: { fontFamily: theme.font, color: theme.text2 },
    grid: { left: 8, right: endLabels ? 132 : 16, top: 14, bottom: o.zoom ? 40 : 8, containLabel: true },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: theme.axis, width: 1 } },
      backgroundColor: theme.surface,
      borderColor: theme.axis,
      textStyle: { color: theme.text, fontFamily: theme.font, fontSize: 12 },
      extraCssText: 'direction: rtl; text-align: right; box-shadow: 0 2px 8px rgba(0,0,0,.12);',
      formatter: (raw: unknown) => {
        const ps = (Array.isArray(raw) ? raw : [raw]) as { seriesName: string; value: Num; color: string; axisValue: string }[];
        if (!ps.length) return '';
        const head = `<div style="font-weight:600;margin-bottom:4px">${escapeHtml(xTooltip(ps[0].axisValue))}</div>`;
        const rows = ps
          .map(
            (p) =>
              `<div style="display:flex;gap:14px;justify-content:space-between;align-items:center"><span><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${p.color};margin-inline-end:6px"></span>${escapeHtml(p.seriesName)}</span><span style="direction:ltr">${p.value == null ? DASH : escapeHtml(o.valueFormat(p.value))}</span></div>`,
          )
          .join('');
        return head + rows;
      },
    },
    xAxis: {
      type: 'category',
      data: o.x,
      boundaryGap: anyBar,
      axisLine: { lineStyle: { color: theme.axis } },
      axisTick: { show: false },
      axisLabel: { color: theme.text2, formatter: (v: string) => xLabel(v), hideOverlap: true, fontFamily: theme.font },
    },
    yAxis: {
      type: log ? 'log' : 'value',
      logBase: 10,
      scale: !log && !o.zeroBased && !anyBar,
      min: log ? undefined : o.yMin,
      max: log ? undefined : o.yMax,
      splitLine: { lineStyle: { color: theme.grid } },
      axisLabel: { color: theme.text2, formatter: (v: number) => o.yFormat(v), fontFamily: theme.font },
    },
    dataZoom: o.zoom ? [{ type: 'inside' }, { type: 'slider', height: 18, bottom: 6, borderColor: theme.grid, textStyle: { color: theme.text2 }, labelFormatter: (_: number, v: string) => xLabel(v) }] : [],
    series: o.series.map((s) =>
      s.type === 'bar'
        ? {
            name: s.name,
            type: 'bar',
            data: s.data,
            stack: s.stack,
            barMaxWidth: 16,
            barGap: '15%',
            itemStyle: { color: s.color, borderRadius: [3, 3, 0, 0] },
            emphasis: { focus: 'none' },
            markArea: s.markArea,
            markLine: s.markLine,
          }
        : {
            name: s.name,
            type: 'line',
            data: plotData(s.data),
            connectNulls: !!o.connectNulls,
            showSymbol: o.x.length <= 24,
            symbolSize: 6,
            lineStyle: { width: 2, color: s.color, type: s.dotted ? 'dotted' : s.dashed ? 'dashed' : 'solid' },
            itemStyle: { color: s.color, borderColor: theme.surface, borderWidth: 2 },
            emphasis: { focus: 'none', scale: false },
            endLabel: endLabels
              ? { show: true, formatter: () => s.endName ?? s.name, color: theme.text, fontFamily: theme.font, fontSize: 11, distance: 6 }
              : undefined,
            markArea: s.markArea,
            markLine: s.markLine,
          },
    ),
  };
}

/** Index of the last non-null value. */
export function lastIndex(data: Num[]): number {
  for (let i = data.length - 1; i >= 0; i--) if (data[i] != null) return i;
  return -1;
}
