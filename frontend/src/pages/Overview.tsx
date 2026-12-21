import { useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { getOverview } from '../api/client';
import type { EnergyMethod, Overview as OverviewData, OverviewLink, OverviewNode, Product, ProvRef } from '../api/types';
import { GlobalControls } from '../components/Controls';
import { DataTable } from '../components/DataTable';
import { FallbackNote, MissingText, useFallbackText } from '../components/Fallback';
import { Page } from '../components/Layout';
import { KHUZESTAN, ProvButton, provFixed, type ProvTarget } from '../components/Provenance';
import { Empty, Q } from '../components/States';
import { DASH, jDate, money, moneyUnit, moneyWithUnit, pct, pctFrac, rial } from '../fa';
import { keep, useMeta } from '../lib/meta';
import { globalSearch, useGlobalParams } from '../lib/params';

export default function Overview() {
  const { params } = useGlobalParams();
  const q = useQuery({
    queryKey: ['overview', params.source, params.ref, params.method, params.unit],
    queryFn: () => getOverview({ source: params.source, ref: params.ref, method: params.method, unit: params.unit }),
    ...keep,
  });
  return (
    <Page title="نمای زنجیره" sub="آخرین ماه کامل برای هر محصول؛ روی هر کارت بزنید تا نمودار قیمت آن باز شود">
      <GlobalControls show={['unit', 'source', 'ref', 'method']} />
      <Q
        q={q}
        isEmpty={(d) => d.nodes.every((n) => n.price == null)}
        empty={
          <div className="panel">
            <Empty
              title="برای این منبع در ۱۲ ماه اخیر قیمتی ثبت نشده است"
              hint={
                params.source === 'bazaar' || params.source === 'global'
                  ? 'قیمت‌های بازار آزاد و جهانی خوراک خودکار ندارند و از «مدیریت داده › قیمت‌های دستی» وارد می‌شوند.'
                  : 'منبع دیگری انتخاب کنید یا وضعیت جمع‌آورها را در «مدیریت داده» ببینید.'
              }
              to={params.source === 'bazaar' || params.source === 'global' ? '/admin/prices' : '/admin/runs'}
              toLabel={params.source === 'bazaar' || params.source === 'global' ? 'ورود قیمت دستی' : 'اجرای جمع‌آورها'}
            />
          </div>
        }
      >
        {(d) => <OverviewBody d={d} method={params.method} source={params.source} />}
      </Q>
    </Page>
  );
}

// ------------------------------------------------------------------ official bands
/**
 * Compare a node with its official band. Bands are set against a named product (billet or,
 * for some products, rebar); ratio_to_ref is against the reference billet, so a band on another
 * product is compared with price ÷ that product's price from the same overview.
 */
interface BandCheck {
  ratio: number | null; // fraction
  refName: string;
  status: 'above' | 'below' | 'ok' | null;
}
function checkBand(n: OverviewNode, byCode: Map<string, OverviewNode>): BandCheck | null {
  const o = n.official;
  if (!o) return null;
  const refNode = byCode.get(o.ref_product);
  let ratio: number | null = null;
  if (o.ref_product === 'billet') ratio = n.ratio_to_ref;
  else if (n.price != null && refNode?.price) ratio = n.price / refNode.price;
  const refName = refNode?.name_fa ?? o.ref_product;
  if (ratio == null) return { ratio, refName, status: null };
  const p = ratio * 100;
  const status = o.max_pct != null && p > o.max_pct ? 'above' : o.min_pct != null && p < o.min_pct ? 'below' : 'ok';
  return { ratio, refName, status };
}

function officialText(o: OverviewNode['official']): string | null {
  if (!o) return null;
  if (o.min_pct != null && o.max_pct != null) return `${pct(o.min_pct)} تا ${pct(o.max_pct)}`;
  if (o.max_pct != null) return `حداکثر ${pct(o.max_pct)}`;
  if (o.min_pct != null) return `حداقل ${pct(o.min_pct)}`;
  return null;
}

/** Provenance of the reference billet chosen in the controls. */
function refTarget(d: OverviewData): ProvTarget | null {
  const ym = d.ref.ym ?? d.ym;
  if (!ym || d.ref.value == null) return null;
  const ref: ProvRef =
    d.ref.code === 'ime_billet'
      ? { kind: 'price', product: 'billet', source: 'ime', ym }
      : { kind: 'codal', ticker: KHUZESTAN, product: 'billet', market: d.ref.code.replace('codal_', ''), ym };
  return provFixed(d.ref.name_fa, ref);
}

function fxTarget(d: OverviewData): ProvTarget | null {
  const date = d.fx.date;
  if (!date) return null;
  const period = date.length > 7 ? { day: date } : { ym: date };
  return {
    label: 'دلار',
    dims: [
      {
        key: 'fx',
        label: 'نرخ',
        options: [
          ...(d.fx.free != null ? [{ value: 'free', label: 'دلار آزاد' }] : []),
          ...(d.fx.nima != null ? [{ value: 'nima', label: 'نیما' }] : []),
        ],
      },
    ],
    build: (v) => (v.fx ? { kind: 'fx', fx: v.fx, ...period } : null),
  };
}

function OverviewBody({ d, method, source }: { d: OverviewData; method: EnergyMethod; source: string }) {
  const meta = useMeta();
  const unit = d.unit;
  const byCode = useMemo(() => new Map(d.nodes.map((n) => [n.product, n])), [d]);
  const outside = d.nodes
    .map((n) => ({ n, c: checkBand(n, byCode) }))
    .filter((x): x is { n: OverviewNode; c: BandCheck } => !!x.c && (x.c.status === 'above' || x.c.status === 'below'));
  return (
    <>
      <div className="panel" style={{ display: 'flex', gap: 28, flexWrap: 'wrap', alignItems: 'baseline' }}>
        <div>
          <div className="small muted">ماه مبنا</div>
          <div style={{ fontWeight: 600 }}>{jDate(d.ym)}</div>
        </div>
        <div>
          <div className="small muted">{d.ref.name_fa}</div>
          <div style={{ fontWeight: 600, fontSize: 17 }}>
            {d.ref.value == null ? 'ثبت نشده' : moneyWithUnit(d.ref.value, unit)}
            {d.ref.ym && d.ref.ym !== d.ym && <span className="small muted"> ({jDate(d.ref.ym)})</span>}
          </div>
        </div>
        <ProvButton target={refTarget(d)} className="inline" />
        <div>
          <div className="small muted">دلار آزاد ({jDate(d.fx.date)})</div>
          <div style={{ fontWeight: 600 }}>{d.fx.free == null ? DASH : `${rial(d.fx.free)} ریال`}</div>
        </div>
        <div>
          <div className="small muted">نیما</div>
          <div style={{ fontWeight: 600 }}>{d.fx.nima == null ? DASH : `${rial(d.fx.nima)} ریال`}</div>
        </div>
        <ProvButton target={fxTarget(d)} className="inline" />
      </div>
      {outside.length > 0 && (
        <div className="panel" role="status">
          <h3 style={{ margin: 0 }}>⚠ بیرون از نسبت رسمی قیمت‌گذاری</h3>
          <ul className="out-list">
            {outside.map(({ n, c }) => (
              <li key={n.product}>
                {n.name_fa}: <b className="num">{pctFrac(c.ratio)}</b> قیمت {c.refName} — {c.status === 'above' ? 'بالاتر از سقف' : 'پایین‌تر از کف'} رسمی ({officialText(n.official)})
              </li>
            ))}
          </ul>
          <p className="note">نسبت‌های رسمی در «مدیریت داده › نسبت‌های رسمی» ثبت شده‌اند و تأیید منبع آن‌ها با کاربر است.</p>
        </div>
      )}
      <div className="panel">
        <div className="panel-head">
          <h2>زنجیره</h2>
          <span className="unit">قیمت‌ها: {moneyUnit(unit)} · نسبت به {d.ref.name_fa} · برچسب بالای هر کارت: حلقه‌ای که آن را می‌سازد (اختلاف قیمت و حاشیه پس از انرژی)</span>
        </div>
        <div className="flow-scroll">
          <ChainFlow d={d} products={meta.data?.products ?? []} byCode={byCode} method={method} source={source} />
        </div>
      </div>
      <div className="panel">
        <div className="panel-head">
          <h2>حلقه‌های زنجیره</h2>
          <span className="unit">{moneyUnit(unit)}</span>
        </div>
        <LinksTable d={d} byCode={byCode} method={method} source={source} />
      </div>
    </>
  );
}

// ------------------------------------------------------------------ layout of the flow
interface FlowRow {
  root: string;
  label: string;
  cols: string[][];
}
interface FlowLayout {
  upstream: string[][];
  rows: FlowRow[];
  ncols: number;
}

const STAGE_BRANCH: Record<string, string> = { long: 'محصولات طویل', flat: 'محصولات تخت' };

/**
 * Depth = longest chain of links from a raw material. Semi-finished products (stage «semi»)
 * start one row each; everything produced from them (and their stage peers) joins that row.
 * Everything before them forms the upstream band. Without «semi» nodes the whole chain is one band.
 */
function computeLayout(nodes: OverviewNode[], links: OverviewLink[], products: Product[]): FlowLayout {
  const order = (c: string) => products.find((p) => p.code === c)?.sort_order ?? 999;
  const stage = new Map(nodes.map((n) => [n.product, n.stage]));
  const producedBy = new Map<string, OverviewLink[]>();
  for (const l of links) producedBy.set(l.output, [...(producedBy.get(l.output) ?? []), l]);
  const depth = new Map<string, number>();
  const visiting = new Set<string>();
  const depthOf = (p: string): number => {
    if (depth.has(p)) return depth.get(p)!;
    const ls = producedBy.get(p);
    if (!ls || visiting.has(p)) return 0;
    visiting.add(p);
    const dd = Math.max(...ls.flatMap((l) => l.inputs.map((i) => depthOf(i.product) + 1)));
    visiting.delete(p);
    depth.set(p, dd);
    return dd;
  };
  const codes = nodes.map((n) => n.product);
  for (const c of codes) if (producedBy.has(c)) depthOf(c);
  for (const c of codes) {
    if (depth.has(c)) continue;
    const feeds = links.filter((l) => l.inputs.some((i) => i.product === c));
    if (feeds.length) depth.set(c, Math.max(0, Math.min(...feeds.map((l) => depthOf(l.output))) - 1));
  }
  for (const n of nodes) {
    if (depth.has(n.product)) continue;
    const peer = nodes.find((m) => m.stage === n.stage && depth.has(m.product));
    depth.set(n.product, peer ? depth.get(peer.product)! : 0);
  }

  const roots = codes.filter((c) => stage.get(c) === 'semi').sort((a, b) => order(a) - order(b));
  const byDepth = (list: string[], base = 0) => {
    const max = Math.max(0, ...list.map((c) => depth.get(c)! - base));
    const cols: string[][] = Array.from({ length: max + 1 }, () => []);
    for (const c of list) cols[Math.max(0, depth.get(c)! - base)].push(c);
    for (const col of cols) col.sort((a, b) => order(a) - order(b));
    return cols;
  };
  if (!roots.length) {
    const cols = byDepth(codes).filter((c) => c.length);
    return { upstream: cols, rows: [], ncols: cols.length };
  }

  const branch = new Map<string, string | null>();
  const branchOf = (c: string, seen = new Set<string>()): string | null => {
    if (branch.has(c)) return branch.get(c)!;
    if (roots.includes(c)) return c;
    if (seen.has(c)) return null;
    seen.add(c);
    for (const l of producedBy.get(c) ?? []) {
      for (const i of l.inputs) {
        const b = branchOf(i.product, seen);
        if (b) return b;
      }
    }
    return null;
  };
  for (const c of codes) branch.set(c, branchOf(c));
  for (const c of codes) {
    if (branch.get(c)) continue;
    const peer = codes.find((m) => m !== c && stage.get(m) === stage.get(c) && branch.get(m));
    if (peer && (depth.get(c) ?? 0) >= Math.min(...roots.map((r) => depth.get(r)!))) branch.set(c, branch.get(peer)!);
  }

  const upstream = byDepth(codes.filter((c) => !branch.get(c))).filter((c) => c.length);
  const rows: FlowRow[] = roots.map((root) => {
    const members = codes.filter((c) => branch.get(c) === root);
    const cols = byDepth(members, depth.get(root)!);
    const stages = members.map((m) => stage.get(m)).filter((s): s is string => !!s && s in STAGE_BRANCH);
    const label = stages.length ? STAGE_BRANCH[stages[0]] : `شاخه ${nodes.find((n) => n.product === root)?.name_fa ?? root}`;
    return { root, label, cols };
  });
  const ncols = Math.max(upstream.length, ...rows.map((r) => r.cols.length));
  // a branch that ends early spreads its last column over the free columns (e.g. long products)
  // one product per free column, the rest stacked in the final column
  for (const r of rows) {
    const free = ncols - r.cols.length;
    const last = r.cols[r.cols.length - 1];
    if (free <= 0 || last.length <= 1) continue;
    const items = last.splice(1);
    for (let k = 0; k < free && items.length; k++) r.cols.push(k < free - 1 ? items.splice(0, 1) : items.splice(0));
  }
  return { upstream, rows, ncols };
}

const MIN_COL_W = 150;

interface Edge {
  key: string;
  path: string;
  from: string;
  to: string;
}

function ChainFlow({ d, products, byCode, method, source }: { d: OverviewData; products: Product[]; byCode: Map<string, OverviewNode>; method: EnergyMethod; source: string }) {
  const layout = useMemo(() => computeLayout(d.nodes, d.links, products), [d, products]);
  const box = useRef<HTMLDivElement>(null);
  const nodeEls = useRef(new Map<string, HTMLElement>());
  const [size, setSize] = useState(0);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [hover, setHover] = useState<string | null>(null);

  // row key and column of each product, for routing
  const place = useMemo(() => {
    const m = new Map<string, { row: string; col: number }>();
    layout.upstream.forEach((col, ci) => col.forEach((c) => m.set(c, { row: 'up', col: ci })));
    for (const r of layout.rows) r.cols.forEach((col, ci) => col.forEach((c) => m.set(c, { row: r.root, col: ci })));
    return m;
  }, [layout]);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    // height changes too (fonts loading, data arriving) so connectors are re-measured
    const ro = new ResizeObserver(() => setSize(el.clientWidth * 100000 + el.clientHeight));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const base = el.getBoundingClientRect();
    const X = (v: number) => v - base.left;
    const Y = (v: number) => v - base.top;
    const anchorY = (r: DOMRect) => Y(r.top + Math.min(r.height / 2, 36));
    const gap = el.querySelector('.flow-gap')?.getBoundingClientRect();
    const out: Edge[] = [];
    for (const l of d.links) {
      const t = nodeEls.current.get(l.output);
      const pt = place.get(l.output);
      if (!t || !pt) continue;
      const tr = t.getBoundingClientRect();
      for (const i of l.inputs) {
        const s = nodeEls.current.get(i.product);
        const ps = place.get(i.product);
        if (!s || !ps) continue;
        const sr = s.getBoundingClientRect();
        const x1 = X(sr.left);
        const y1 = anchorY(sr);
        const x2 = X(tr.right);
        const y2 = anchorY(tr);
        let path: string;
        if (ps.row === pt.row && pt.col === ps.col + 1) {
          // neighbouring columns: a curve right → left (RTL)
          const mx = (x1 + x2) / 2;
          path = `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;
        } else if (ps.row === pt.row) {
          // further along the same row: over the top of the row, then in from the target's right side
          const rowEl = t.closest('.flow-row, .flow-band') as HTMLElement | null;
          const yb = Y((rowEl ?? t).getBoundingClientRect().top) + 8;
          const xs = x1 - 12;
          const xr = x2 + 12;
          path = `M${x1},${y1} H${xs} V${yb} H${xr} V${y2} H${x2}`;
        } else {
          // upstream → a branch row: down the source column's gap, across the steelmaking connector, down into the target
          const xs = x1 - 12;
          const gy = gap ? Y(gap.top + gap.height / 2) : Y(tr.top) - 20;
          const xe = x2 + 12;
          path = `M${x1},${y1} H${xs} V${gy} H${xe} V${y2} H${x2}`;
        }
        out.push({ key: `${l.code}:${i.product}`, path, from: i.product, to: l.output });
      }
    }
    setEdges(out);
  }, [d, size, place]);

  const incoming = (code: string) => d.links.filter((l) => l.output === code);
  const grid = { gridTemplateColumns: `repeat(${layout.ncols}, minmax(${MIN_COL_W}px, 1fr))` };
  const card = (code: string) => {
    const n = byCode.get(code);
    if (!n) return null;
    return (
      <div key={code} onMouseEnter={() => setHover(code)} onMouseLeave={() => setHover(null)}>
        {incoming(code).map((l) => (
          <LinkTag key={l.code} l={l} unit={d.unit} byCode={byCode} method={method} baseYm={d.ym} source={source} />
        ))}
        <NodeCard
          n={n}
          unit={d.unit}
          baseYm={d.ym}
          source={source}
          isRef={code === 'billet'}
          weekLabel={source === 'ime' ? 'هفته اخیر' : source === 'codal' ? 'هفته اخیر (بورس)' : 'هفته اخیر'}
          refName={d.ref.name_fa}
          band={checkBand(n, byCode)}
          setEl={(el) => {
            if (el) nodeEls.current.set(code, el);
            else nodeEls.current.delete(code);
          }}
        />
      </div>
    );
  };
  const columns = (cols: string[][]) =>
    cols.map((col, ci) => (
      <div key={ci} className="flow-col">
        {col.map(card)}
      </div>
    ));

  return (
    <div className="flow" ref={box}>
      <svg className="flow-svg" aria-hidden="true">
        <defs>
          <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0 L8,4 L0,8 z" fill="var(--axis)" />
          </marker>
        </defs>
        {edges.map((e) => (
          <path key={e.key} d={e.path} className={`flow-edge${hover && (hover === e.from || hover === e.to) ? ' hl' : ''}`} markerEnd="url(#arrow)" />
        ))}
      </svg>
      {layout.rows.length > 0 && <div className="flow-section-label">بالادست: سنگ آهن تا آهن اسفنجی و قراضه</div>}
      <div className="flow-band" style={grid}>
        {columns(layout.upstream)}
      </div>
      {layout.rows.length > 0 && (
        <>
          <div className="flow-gap">
            <span>فولادسازی ↓</span>
          </div>
          {layout.rows.map((r) => (
            <div key={r.root} className="flow-band flow-row" style={grid}>
              <span className="flow-row-label">{r.label}</span>
              {columns(r.cols)}
            </div>
          ))}
        </>
      )}
    </div>
  );
}

/** Why a link shows no spread or no margin, in words. */
function linkGap(l: OverviewLink, byCode: Map<string, OverviewNode>, method: EnergyMethod, baseYm: string | null): { text: ReactNode; to?: string } | null {
  if (l.spread == null && l.missing && l.missing.length > 0) {
    return { text: <MissingText missing={l.missing} when={baseYm ? jDate(baseYm) : 'آخرین ماه کامل'} /> };
  }
  if (l.spread == null) {
    const missing = [l.output, ...l.inputs.map((i) => i.product)].filter((c) => byCode.get(c)?.price == null).map((c) => byCode.get(c)?.name_fa ?? c);
    if (missing.length) return { text: `قیمت ${missing.join(' و ')} در ۱۲ ماه اخیر در این منبع ثبت نشده است` };
    return { text: 'ماه مشترکی که همه ورودی‌ها و خروجی قیمت داشته باشند نیست' };
  }
  if (l.margin == null) {
    return method === 'norm'
      ? { text: 'تعرفه انرژی برای این ماه ثبت نشده است — از مدیریت داده وارد کنید', to: '/admin/tariffs' }
      : { text: 'داده انرژی کدال برای این ماه نیست' };
  }
  return null;
}

function LinkTag({ l, unit, byCode, method, baseYm, source }: { l: OverviewLink; unit: string; byCode: Map<string, OverviewNode>; method: EnergyMethod; baseYm: string | null; source: string }) {
  const gap = linkGap(l, byCode, method, baseYm);
  return (
    <div className="link-tag">
      <span className="lt-name">{l.name_fa}</span>
      {l.ym && baseYm && l.ym !== baseYm && <span className="muted"> · {jDate(l.ym)}</span>}
      {l.spread == null ? (
        <div className="lt-gap">{gap?.text}</div>
      ) : (
        <>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6 }}>
            <span>اختلاف قیمت</span>
            <span className={`num ${l.spread < 0 ? 'down' : ''}`}>{money(l.spread, unit)}</span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6 }}>
            <span>پس از انرژی</span>
            {l.margin == null ? (
              <span className="lt-gap">{gap?.to ? <Link to={gap.to}>تعرفه ثبت نشده</Link> : 'نامعلوم'}</span>
            ) : (
              <span className={`num ${l.margin < 0 ? 'down' : ''}`}>
                {money(l.margin, unit)} {l.margin_pct != null && <span className="muted">({pct(l.margin_pct)})</span>}
              </span>
            )}
          </div>
          <FallbackNote fb={l.fallback} chosen={source} className="lt-fallback" />
        </>
      )}
    </div>
  );
}

function NodeCard({
  n,
  unit,
  baseYm,
  isRef,
  refName,
  band,
  weekLabel,
  setEl,
  source,
}: {
  n: OverviewNode;
  unit: string;
  baseYm: string | null;
  source: string;
  isRef: boolean;
  refName: string;
  band: BandCheck | null;
  weekLabel: string;
  setEl: (el: HTMLElement | null) => void;
}) {
  const navigate = useNavigate();
  const { search } = useGlobalParams();
  const off = officialText(n.official);
  const out = band?.status === 'above' || band?.status === 'below';
  const go = () => {
    const s = new URLSearchParams(globalSearch(search));
    s.set('products', n.product);
    navigate(`/prices?${s.toString()}`);
  };
  const ym = n.price_ym ?? baseYm;
  const prov = n.price != null && ym ? provFixed(`قیمت ${n.name_fa}`, { kind: 'price', product: n.product, source, ym }) : null;
  return (
    <div className="node-wrap">
    <button
      ref={setEl}
      type="button"
      className={`node${isRef ? ' ref' : ''}${n.price == null ? ' empty' : ''}${out ? ' out' : ''}${prov ? ' has-prov' : ''}`}
      onClick={go}
      aria-label={`${n.name_fa}: ${n.price == null ? 'بدون قیمت' : moneyWithUnit(n.price, unit)}${out ? ' — بیرون از نسبت رسمی' : ''} — نمایش نمودار قیمت`}
    >
      <div className="n-name">
        <span>{n.name_fa}</span>
        {n.change_pct != null && (
          <span className={`num small ${n.change_pct > 0 ? 'up' : n.change_pct < 0 ? 'down' : ''}`} title="تغییر نسبت به ماه قبلیِ دارای قیمت">
            {n.change_pct > 0 ? '▲' : n.change_pct < 0 ? '▼' : ''} {pct(n.change_pct, true)}
          </span>
        )}
      </div>
      <div className="n-price">
        {n.price == null ? (
          <span className="muted small">در ۱۲ ماه اخیر قیمتی از این منبع ثبت نشده است</span>
        ) : (
          <span className="num">{money(n.price, unit)}</span>
        )}{' '}
        {n.price != null && <span className="n-unit">{moneyUnit(unit)}</span>}
      </div>
      {n.price_ym && n.price_ym !== baseYm && <div className="n-row"><span>ماه قیمت</span><b>{jDate(n.price_ym)}</b></div>}
      <div className="n-row" title={`نسبت به ${refName}`}>
        <span>نسبت به شمش مرجع</span>
        <b>{pctFrac(n.ratio_to_ref)}</b>
      </div>
      {off && band && (
        <div className="n-row" title={`نسبت رسمی: درصد قیمت ${band.refName}`}>
          <span>{n.official?.ref_product === 'billet' ? 'نسبت رسمی' : `رسمی (به ${band.refName})`}</span>
          <b>{off}</b>
        </div>
      )}
      {out && band && (
        <div className="n-flag">
          <span className="badge warn">
            ⚠ {pctFrac(band.ratio)} — {band.status === 'above' ? 'بالاتر از سقف رسمی' : 'پایین‌تر از کف رسمی'}
          </span>
        </div>
      )}
      {n.last_week_price != null && (
        <div className="n-row" title={jDate(n.last_week_date)}>
          <span>{weekLabel}</span>
          <b className="num">{money(n.last_week_price, unit)}</b>
        </div>
      )}
    </button>
    <ProvButton target={prov} className="on-node" />
    </div>
  );
}

function LinksTable({ d, byCode, method, source }: { d: OverviewData; byCode: Map<string, OverviewNode>; method: EnergyMethod; source: string }) {
  const meta = useMeta();
  const fbText = useFallbackText();
  const name = (c: string) => meta.data?.products.find((p) => p.code === c)?.name_fa ?? c;
  return (
    <DataTable
      caption="حلقه‌های زنجیره: اختلاف قیمت و حاشیه"
      csvName={`overview-links-${d.unit}`}
      rows={d.links}
      rowKey={(l) => l.code}
      columns={[
        { key: 'name', label: 'حلقه', render: (l) => l.name_fa, csv: (l) => l.code },
        {
          key: 'io',
          label: 'ورودی ← خروجی',
          render: (l) => <span className="wrap-cell">{`${l.inputs.map((i) => `${name(i.product)} ×${new Intl.NumberFormat('fa-IR').format(i.tons_per_ton)}`).join(' + ')} ← ${name(l.output)}`}</span>,
        },
        { key: 'spread', label: 'اختلاف قیمت', numeric: true, render: (l) => money(l.spread, d.unit), csv: (l) => l.spread },
        { key: 'energy', label: 'هزینه انرژی', numeric: true, render: (l) => money(l.energy_cost, d.unit), csv: (l) => l.energy_cost },
        {
          key: 'margin',
          label: 'حاشیه پس از انرژی',
          numeric: true,
          render: (l) => <span className={l.margin != null && l.margin < 0 ? 'down' : undefined}>{money(l.margin, d.unit)}</span>,
          csv: (l) => l.margin,
        },
        { key: 'pct', label: '٪ قیمت خروجی', numeric: true, render: (l) => pct(l.margin_pct), csv: (l) => l.margin_pct, csvLabel: 'margin_pct (%)' },
        { key: 'ym', label: 'ماه', render: (l) => jDate(l.ym), csv: (l) => l.ym },
        {
          key: 'why',
          label: 'توضیح',
          render: (l) => {
            const g = linkGap(l, byCode, method, d.ym);
            const fb = l.spread == null ? null : fbText(l.fallback);
            if (!g && !fb) return '';
            return (
              <span className="small muted wrap-cell">
                {g && (g.to ? <Link to={g.to}>{g.text}</Link> : g.text)}
                {g && fb && <br />}
                {fb}
              </span>
            );
          },
          csv: (l) => [l.spread == null && l.missing?.length ? `missing: ${l.missing.join(' ')}` : '', l.spread == null ? '' : (l.fallback ?? []).map((f) => `${f.product}<-${f.source}`).join(' ')].filter(Boolean).join('; '),
          csvLabel: 'note',
        },
        {
          key: 'prov',
          label: 'منبع',
          stickyEnd: true,
          render: (l) =>
            l.spread != null && l.ym ? (
              <ProvButton
                target={{
                  label: `حلقهٔ ${l.name_fa}`,
                  dims: [
                    {
                      key: 'metric',
                      label: 'کدام عدد',
                      options: [
                        { value: 'margin', label: 'حاشیه پس از انرژی' },
                        { value: 'spread', label: 'اختلاف قیمت' },
                        { value: 'energy', label: 'هزینه انرژی' },
                      ].filter((o) => o.value !== 'margin' || l.margin != null),
                    },
                  ],
                  build: (v) => ({ kind: 'margin', link: l.code, method, source, ym: l.ym!, metric: v.metric }),
                }}
              />
            ) : (
              ''
            ),
        },
      ]}
    />
  );
}
