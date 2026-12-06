// Smoke test: every route module imports, and every mock endpoint returns data of the expected shape.
// Run: npm run smoke
import { createServer } from 'vite';

const server = await createServer({ server: { middlewareMode: true }, appType: 'custom', logLevel: 'error' });
let failures = 0;
const ok = (cond, msg) => {
  if (!cond) {
    failures++;
    console.error('FAIL', msg);
  } else console.log('ok  ', msg);
};

try {
  for (const p of ['Overview', 'Prices', 'Fx', 'Ratios', 'Margins', 'Balance', 'Codal', 'Login', 'admin/Admin']) {
    const mod = await server.ssrLoadModule(`/src/pages/${p}.tsx`);
    ok(typeof mod.default === 'function', `route module ${p} imports and exports a component`);
  }
  const m = await server.ssrLoadModule('/src/api/mock.ts');
  let threw401 = false;
  try {
    m.meta();
  } catch (e) {
    threw401 = e.status === 401;
  }
  ok(threw401, 'mock answers 401 before login');
  ok(m.login({ username: 'admin', password: 'x' }).role === 'editor', 'login as editor');

  const meta = m.meta();
  ok(meta.products.length >= 15 && meta.links.length > 5 && meta.freshness.length === 6, 'meta');
  const codes = meta.products.map((p) => p.code);
  const aligned = (r, name) => ok(r.series.every((s) => s.data.length === r.x.length), `${name}: series aligned with x (${r.x.length} points)`);

  const ov = m.overview({ source: 'ime', ref: 'codal_domestic', method: 'norm', unit: 'rial' });
  ok(ov.nodes.length === codes.length && ov.links.length === meta.links.length, 'overview nodes/links');
  const billet = ov.ref.value;
  const rel = (c) => ov.nodes.find((n) => n.product === c).price / billet;
  ok(Math.abs(rel('concentrate') - 0.16 * 1.02) < 0.02 && Math.abs(rel('pellet') - 0.23 * 1.02) < 0.03 && rel('hrc') > rel('slab'), 'overview relative price levels');

  const pr = m.prices({ products: ['billet', 'rebar', 'hbi'], source: 'ime', unit: 'rial', grain: 'month' });
  aligned(pr, 'prices month');
  ok(pr.x.length >= 60 && pr.series[2].data.some((v) => v === null), 'prices: ~60 months with gaps');
  aligned(m.prices({ products: ['billet'], source: 'ime', unit: 'usd', grain: 'day', from: '1405/07', to: '1405/09' }), 'prices day usd');
  const fx = m.fx({ grain: 'month' });
  aligned(fx, 'fx');
  ok(fx.series[0].data.at(-1) > fx.series[0].data[0] * 5, 'free dollar rises over time');
  aligned(m.ratiosRef({ source: 'ime', ref: 'codal_domestic' }), 'ratios/ref');
  const mx = m.ratioMatrix({ ym: '1405/08', source: 'ime' });
  ok(mx.matrix.length === mx.products.length && mx.matrix.every((r) => r.length === mx.products.length), 'ratios/matrix square');
  aligned(m.ratioPair({ a: 'rebar', b: 'billet', source_a: 'ime', source_b: 'ime' }), 'ratios/pair');
  const mg = m.margins({ method: 'actual', unit: 'rial', source: 'ime' });
  ok(mg.links.every((l) => l.spread.length === mg.x.length) && mg.calibration.length > 0 && mg.caveats.length > 0, 'margins actual');
  const bal = m.balance('billet');
  ok(bal.has_national && bal.monthly.production['1404'].length === 12, 'balance billet');
  ok(m.balance('sections').has_national === false, 'balance: empty national case');
  const cb = m.codalBillet({});
  ok(cb.rows.at(-1).domestic_rate === 821402507, 'codal billet Aban 1405 = 821,402,507');
  const cc = m.codalCompany('فخوز');
  ok(cc.products.every((p) => p.rate.length === cc.x.length) && cc.energy.length === 2, 'codal company');
  ok(m.codalLetters({}).length > 50, 'codal letters');
  for (const f of ['adminLinks', 'adminTariffs', 'adminOfficialRatios', 'adminUsers']) ok(m[f]().length > 0, f);
  ok(m.adminUnmapped('ime').length > 0, 'adminUnmapped');
  ok(m.adminNationalStats({ product: 'billet', year: 1405 }).length > 0, 'adminNationalStats');
  ok(m.adminPrices({ source: 'bazaar' }).length > 0, 'adminPrices');
  ok(m.adminCollectorRuns(50).length > 0, 'adminCollectorRuns');

  m.logout();
  m.login({ username: 'viewer1', password: 'x' });
  let threw403 = false;
  try {
    m.adminUsers();
  } catch (e) {
    threw403 = e.status === 403;
  }
  ok(threw403, 'viewer gets 403 on admin');
} catch (e) {
  failures++;
  console.error(e);
} finally {
  await server.close();
}
console.log(failures ? `\n${failures} failure(s)` : '\nall smoke checks passed');
process.exit(failures ? 1 : 0);
