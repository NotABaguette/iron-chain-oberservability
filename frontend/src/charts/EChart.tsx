// Minimal ECharts wrapper with tree-shaken imports (only the charts/components used here).
import { useEffect, useRef } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart } from 'echarts/charts';
import {
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
} from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import type { EChartsCoreOption } from 'echarts/core';

echarts.use([
  LineChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  AxisPointerComponent,
  MarkAreaComponent,
  MarkLineComponent,
  DataZoomComponent,
  CanvasRenderer,
]);

export type ChartOption = EChartsCoreOption;

// ---- end-label collisions
// Direct end labels name each line where it ends. When two ends sit closer than a label's height
// the labels would overprint, and nudging them apart detaches them from their lines; keeping only
// some of them leaves a label at a point where several lines meet, which names none of them clearly.
// So when any two collide, every end label of that chart is dropped (and the space reserved for them
// released): the legend above the chart (always present for two or more series) and the tooltip
// carry identity. Re-checked after every render, so zooming or resizing can bring them back.
const LABEL_H = 16; // px: 11px text plus a little air
const LABEL_W = 110; // px: ends further apart horizontally than this cannot collide
const NO_LABEL_GRID_RIGHT = 16;

type SeriesLike = { type?: string; data?: unknown[]; endLabel?: { show?: boolean } };
interface EndLabelPlan {
  wanted: boolean[];
  gridRight: unknown;
}

function endLabelPlan(option: ChartOption): EndLabelPlan {
  const o = option as { series?: SeriesLike[]; grid?: { right?: unknown } };
  return { wanted: (o.series ?? []).map((s) => s.type === 'line' && !!s.endLabel?.show), gridRight: o.grid?.right };
}

function lastInWindow(data: unknown[], start: number, end: number): [number, number] | null {
  for (let i = Math.min(end, data.length - 1); i >= start; i--) {
    const raw = data[i];
    const v = raw != null && typeof raw === 'object' && 'value' in raw ? (raw as { value: unknown }).value : raw;
    if (typeof v === 'number' && Number.isFinite(v)) return [i, v];
  }
  return null;
}

function declutterEndLabels(c: echarts.ECharts, plan: EndLabelPlan, shown: { current: boolean }) {
  if (!plan.wanted.some(Boolean)) return;
  const opt = c.getOption() as { series?: SeriesLike[]; dataZoom?: { startValue?: number; endValue?: number }[] };
  const series = opt.series ?? [];
  const n = Math.max(0, ...series.map((s) => s.data?.length ?? 0));
  const dz = opt.dataZoom?.[0];
  const start = dz?.startValue ?? 0;
  const end = dz?.endValue ?? n - 1;
  const ends: { x: number; y: number }[] = [];
  series.forEach((s, i) => {
    if (!plan.wanted[i] || !s.data) return;
    const last = lastInWindow(s.data, start, end);
    if (!last) return;
    const px = c.convertToPixel({ xAxisIndex: 0, yAxisIndex: 0 }, last) as number[] | undefined;
    if (px && Number.isFinite(px[0]) && Number.isFinite(px[1])) ends.push({ x: px[0], y: px[1] });
  });
  const collide = ends.some((a, i) => ends.some((b, j) => j > i && Math.abs(a.y - b.y) < LABEL_H && Math.abs(a.x - b.x) < LABEL_W));
  const show = !collide;
  if (show === shown.current) return;
  shown.current = show;
  c.setOption({
    grid: { right: show ? plan.gridRight : NO_LABEL_GRID_RIGHT },
    series: series.map((_, i) => (plan.wanted[i] ? { endLabel: { show } } : {})),
  });
}

interface Props {
  option: ChartOption;
  height?: number;
  label: string; // accessible description of the chart
  onClickX?: (x: string) => void;
}

export function EChart({ option, height = 300, label, onClickX }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const clickRef = useRef(onClickX);
  clickRef.current = onClickX;
  const plan = useRef<EndLabelPlan>({ wanted: [], gridRight: undefined });
  const shown = useRef(true);
  const lastOption = useRef<ChartOption | null>(null);

  useEffect(() => {
    if (!el.current) return;
    const c = echarts.init(el.current, undefined, { renderer: 'canvas' });
    chart.current = c;
    c.on('click', (p: unknown) => {
      const name = (p as { name?: string }).name;
      if (name && clickRef.current) clickRef.current(name);
    });
    c.on('finished', () => declutterEndLabels(c, plan.current, shown));
    const ro = new ResizeObserver(() => c.resize());
    ro.observe(el.current);
    // The canvas measures text once: draw again when the site's font has arrived.
    let live = true;
    void document.fonts?.ready.then(() => {
      if (live && lastOption.current) c.setOption(lastOption.current, { notMerge: true });
    });
    return () => {
      live = false;
      ro.disconnect();
      c.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    lastOption.current = option;
    plan.current = endLabelPlan(option);
    shown.current = true;
    chart.current?.setOption(option, { notMerge: true, lazyUpdate: true });
  }, [option]);

  return <div ref={el} className="chart" style={{ height }} role="img" aria-label={label} />;
}
