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
  for (const p of ['Overview', 'Prices', 'Fx', 'Ratios', 'Margins', 'Balance', 'Codal', 'Login', 'admin/Admin', 'Quality', 'Global', 'GlobalImport']) {
    const mod = await server.ssrLoadModule(`/src/pages/${p}.tsx`);
    ok(typeof mod.default === 'function', `route module ${p} imports and exports a component`);
  }
  const ds = await server.ssrLoadModule('/src/pages/admin/DataSources.tsx');
  ok(typeof ds.DataSources === 'function', 'admin/DataSources imports and exports a component');
  const pw = await server.ssrLoadModule('/src/components/PasswordDialog.tsx');
  ok(typeof pw.PasswordDialog === 'function', 'PasswordDialog imports');

  // helpers: Jalali day arithmetic, server-route detection, formatting
  const ym = await server.ssrLoadModule('/src/lib/ym.ts');
  ok(ym.isJalaliLeap(1399) && ym.isJalaliLeap(1403) && !ym.isJalaliLeap(1404) && !ym.isJalaliLeap(1405), 'Jalali leap years 1399, 1403 (not 1404, 1405)');
  ok(ym.jDaysBetween('1405/09/01', '1405/09/30') === 29 && ym.jDaysBetween('1404/12/29', '1405/01/01') === 1 && ym.jDaysBetween('1403/12/30', '1404/01/01') === 1, 'jDaysBetween across months and Nowruz');
  ok(ym.jDaysBetween('1405/06/31', '1405/07/01') === 1 && ym.jDaysBetween('1405/08', '1405/09/01') === 30, 'jDaysBetween: 31-day months, month strings');
  const client = await server.ssrLoadModule('/src/api/client.ts');
  const { ApiError } = client;
  ok(client.isMissingRoute(new ApiError(404, 'مسیر یافت نشد.')) && client.isMissingRoute(new ApiError(405, 'Method Not Allowed')), 'isMissingRoute: unknown path (404) and old server (405)');
  ok(!client.isMissingRoute(new ApiError(404, 'برای قراضه در آبان 1405 قیمتی ثبت نشده است.')) && !client.isMissingRoute(new ApiError(500, 'x')), 'isMissingRoute: a real "no value" 404 is not a missing route');
  const fa = await server.ssrLoadModule('/src/fa.ts');
  ok(fa.bytes(812345678) === '۷۷۵ مگابایت' && fa.bytes(0) === '۰ بایت', `bytes(): ${fa.bytes(812345678)}`);
  ok(fa.ago('2026-12-21T07:00:00Z', '2026-12-21T10:00:00Z') === '۳ ساعت پیش' && fa.ago('2026-12-25T10:00:00Z', '2026-12-21T10:00:00Z') === '۴ روز دیگر', 'ago(): past and future');
  ok(fa.isoJ('2026-12-21T08:30:00Z').includes('آذر') && fa.faText('ماه 1405/09') === 'ماه ۱۴۰۵/۰۹', 'isoJ() in Tehran time, faText() digits');
  const prov = await server.ssrLoadModule('/src/components/Provenance.tsx');
  ok(prov.provValue(880000000, 'rial_per_ton').includes('۸۸۰') && prov.provValue(0.22, 'ratio').includes('۲۲'), 'provValue: rial per ton, ratio as percent');
  ok(prov.periodOptions(['1405/07', '1405/08', '1405/09'], [1, null, 3]).map((o) => o.value).join() === '1405/09,1405/07', 'periodOptions: newest first, skips empty months');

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

  // newer contract sections: quality, provenance, global series, data admin, password
  const qa = m.quality();
  ok(qa.sources.length >= 4 && qa.completeness.every((r) => r.missing.length <= 24) && qa.audit.checks.length > 0, 'quality');
  const pPrice = m.provenance({ kind: 'price', product: 'billet', source: 'ime', ym: '1405/08' });
  ok(pPrice.evidence.type === 'ime_trades' && pPrice.evidence.rows.length > 0 && pPrice.unit === 'rial_per_ton', 'provenance price (ime trades)');
  const pCodal = m.provenance({ kind: 'codal', ticker: 'فخوز', product: 'billet', ym: '1405/08' });
  ok(pCodal.evidence.type === 'codal_letter' && pCodal.links.length > 0, 'provenance codal letter');
  ok(m.provenance({ kind: 'fx', fx: 'free', ym: '1405/08' }).evidence.type === 'fx_days', 'provenance fx days');
  const pRatio = m.provenance({ kind: 'ratio', product: 'rebar', b: 'billet', source: 'ime', ym: '1405/08' });
  ok(pRatio.components.length === 2 && pRatio.components.every((c) => c.ref && c.ref.kind === 'price'), 'provenance ratio: two parts, each with its own reference');
  ok(m.provenance({ kind: 'margin', link: 'dri', method: 'norm', source: 'ime', ym: '1405/08' }).components.some((c) => c.ref === null), 'provenance margin: energy part without a reference');
  const gl = m.globalSeriesList();
  ok(gl.length > 0 && gl.every((s) => Array.isArray(s.instruments)), 'global series list');
  const gd = m.globalSeriesDetail(gl[0].code, {});
  ok(gd.x.length === gd.values.length && gd.x.length > 0, 'global series detail aligned');
  const file = { name: 'platts.xlsx' };
  const dry = m.adminGlobalImport({ file, preset: 'platts_excel', dry_run: true });
  ok(dry.import_id === null && dry.preview.length > 0 && dry.unknown_symbols.length > 0, 'global import dry run');
  ok(m.adminGlobalImport({ file, preset: 'platts_excel', dry_run: false }).import_id != null && m.adminGlobalImports().length >= 2, 'global import apply');
  const rev = m.adminGlobalRevisions('pending');
  ok(rev.length > 0 && m.adminGlobalDecide(rev[0].id, true).status === 'accepted' && m.adminGlobalRevisions('pending').length === rev.length - 1, 'global revision accept');
  const src = m.dataSources();
  ok(src.length === 5 && src.find((x) => x.source === 'manual').auto === false, 'data sources');
  ok(m.dataSetAuto('ime', false).auto === false && m.dataSetAuto('ime', true).auto === true, 'data source auto switch');
  const job = m.dataRecollect('codal', '1400/01');
  ok(job.status === 'queued' && job.next_try_at && job.progress.total > 0, 'recollect codal: queued, next try time');
  let threw409 = false;
  try {
    m.dataRecollect('codal');
  } catch (e) {
    threw409 = e.status === 409;
  }
  ok(threw409, 'recollect: 409 while a job runs');
  ok(m.dataJobs()[0].progress.done > 0 && m.dataCancelJob(job.id).status === 'stopped', 'jobs progress and cancel');
  let threw422 = false;
  try {
    m.dataReset('fx', 'ime');
  } catch (e) {
    threw422 = e.status === 422;
  }
  ok(threw422, 'reset: 422 when the typed name does not match');
  const reset = m.dataReset('fx', 'fx');
  ok(reset.ok && reset.backup.startsWith('backups/') && reset.deleted.fx_rate > 0, 'reset: backup folder and deleted counts');
  const imp = m.dataImport('fx', { name: 'fx.xlsx' }, true);
  ok(imp.dry_run && imp.preview.length > 0 && imp.errors.every((e) => typeof e.row === 'number'), 'own-file import dry run');
  // IME trade report: a new day is inserted, the same day again is only compared; the same file twice is a 409
  const ime = await server.ssrLoadModule('/src/pages/admin/ImeImport.tsx');
  const d1 = m.dataImport('ime', { name: 'ime_trade_report_1405-09-30.csv' }, true);
  ok(ime.isImeReport(d1) && d1.days.every((d) => d.action === 'insert') && ime.imeLead(d1, false) === '۴ ردیف زنجیره وارد می‌شود، ۵ ردیف خارج از زنجیره کنار گذاشته می‌شود', `IME dry run, new day: ${ime.imeLead(d1, false)}`);
  m.dataImport('ime', { name: 'ime_trade_report_1405-09-30.csv' }, false);
  let dup409 = false;
  try {
    m.dataImport('ime', { name: 'ime_trade_report_1405-09-30.csv' }, true);
  } catch (e) {
    dup409 = e.status === 409;
  }
  ok(dup409, 'IME: the same file again is a 409, also on a dry run');
  const d2 = m.dataImport('ime', { name: 'ime_trade_report_1405-09-30-edited.csv' }, true);
  ok(d2.compare.length === 1 && d2.compare[0].different.length === 1 && ime.imeLead(d2, false).includes('فقط با داده‌های ذخیره‌شده مقایسه می‌شود'), `IME dry run, stored day: ${ime.imeLead(d2, false)}`);
  ok(m.dataImports().length >= 1 && m.dataImports('ime')[0].file_name.startsWith('ime_trade_report'), 'past imports list');
  // IME settlement split (contract «IME settlement split»)
  const head = m.prices({ products: ['billet', 'galvanized'], source: 'ime', unit: 'rial', grain: 'month', from: '1400/01', to: '1405/09' });
  ok(head.series.length === 2 && head.series[0].settlement === 'cash' && head.series[1].settlement === 'credit' && head.series.every((x) => x.headline), 'prices: one headline line per product, group named');
  ok(head.breaks.length === 1 && head.breaks[0].x === '1401/05', 'prices: break where unlabelled history ends');
  const split = m.prices({ products: ['billet'], source: 'ime', unit: 'rial', grain: 'month', from: '1400/01', to: '1405/09', settlement: 'split' });
  ok(split.series.map((x) => x.key).join() === 'billet:cash,billet:credit,billet:unknown', `prices split keys: ${split.series.map((x) => x.key).join()}`);
  const i0 = split.x.indexOf('1401/02');
  ok(split.series[0].data[i0] == null && split.series[2].data[i0] != null, 'split: unlabelled months only in «نامشخص»');
  ok(m.prices({ products: ['billet'], source: 'codal', unit: 'rial', grain: 'month', settlement: 'split' }).series[0].settlement === undefined, 'other sources ignore settlement');
  const pv = m.provenance({ kind: 'price', product: 'billet', source: 'ime', ym: '1405/08' });
  ok(pv.other_group?.settlement === 'credit' && pv.evidence.rows.every((r) => r.settlement === 'نقدی') && pv.method_fa.includes('پرداخت نقدی'), 'provenance: group in method, settlement per trade, other_group');
  ok(m.meta().products.find((x) => x.code === 'billet').ime_settlement === 'cash', 'meta: product headline group');
  let pwShort = false;
  try {
    m.changePassword({ current: 'x', new: 'short' });
  } catch (e) {
    pwShort = e.status === 422;
  }
  ok(pwShort && m.changePassword({ current: 'x', new: 'longenough1' }).ok, 'password: 422 when short, ok otherwise');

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
