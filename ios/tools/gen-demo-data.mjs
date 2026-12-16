// Regenerates ios/IronChain/Resources/DemoData/*.json from frontend/src/api/mock.ts,
// so the app's demo mode shows exactly the web app's mock data.
// Usage (Node 22.6+ with type stripping): node ios/tools/gen-demo-data.mjs
import { mkdtempSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const src = join(root, 'frontend', 'src');
const tmp = mkdtempSync(join(tmpdir(), 'orechain-mock-'));
mkdirSync(join(tmp, 'api')); mkdirSync(join(tmp, 'lib'));
const fix = (s) => s.replace(/from '(\.\.?\/[^']+)'/g, (m, p) => p.endsWith('.ts') ? m : "from '" + p + ".ts'");
writeFileSync(join(tmp, 'api', 'mock.ts'), fix(readFileSync(join(src, 'api', 'mock.ts'), 'utf8')));
writeFileSync(join(tmp, 'api', 'errors.ts'), fix(readFileSync(join(src, 'api', 'errors.ts'), 'utf8')));
writeFileSync(join(tmp, 'api', 'types.ts'), readFileSync(join(src, 'api', 'types.ts'), 'utf8'));
writeFileSync(join(tmp, 'lib', 'ym.ts'), fix(readFileSync(join(src, 'lib', 'ym.ts'), 'utf8')));
const m = await import(pathToFileURL(join(tmp, 'api', 'mock.ts')).href);

const out = join(root, 'ios', 'IronChain', 'Resources', 'DemoData');
mkdirSync(out, { recursive: true });
const files = {};
const put = (name, v) => { files[name] = v; };

m.login({ username: 'demo', password: 'demo' });
const meta = m.meta();
put('meta', meta);
put('me', m.me());
const allProducts = meta.products.map((p) => p.code);
const sources = ['ime', 'codal', 'bazaar', 'global'];
const refs = ['codal_domestic', 'codal_export', 'codal_blend', 'ime_billet'];
for (const source of sources) for (const ref of refs) for (const method of ['norm', 'actual']) for (const unit of ['rial', 'usd'])
  put('overview_' + [source, ref, method, unit].join('_'), m.overview({ source, ref, method, unit }));
for (const source of sources) for (const unit of ['rial', 'usd']) {
  put('prices_' + source + '_' + unit + '_month', m.prices({ products: allProducts, source, unit, grain: 'month' }));
  // Daily series are limited to the last 12 months to keep the bundle small (the app filters by range).
  put('prices_' + source + '_' + unit + '_day', m.prices({ products: allProducts, source, unit, grain: 'day', from: meta.months.max.slice(0, 4) - 1 + meta.months.max.slice(4) }));
}
put('fx_month', m.fx({ grain: 'month' }));
put('fx_day', m.fx({ grain: 'day', from: meta.months.max.slice(0, 4) - 1 + meta.months.max.slice(4) }));
for (const source of sources) for (const ref of refs)
  put('ratios_ref_' + source + '_' + ref, m.ratiosRef({ source, ref }));
for (const source of sources) for (const method of ['norm', 'actual']) for (const unit of ['rial', 'usd'])
  put('margins_' + [source, method, unit].join('_'), m.margins({ source, method, unit }));
for (const p of allProducts) put('balance_' + p, m.balance(p));
put('codal_billet', m.codalBillet({}));
meta.companies.forEach((c, i) => put('codal_company_' + i, m.codalCompany(c.ticker)));
put('codal_letters', m.codalLetters({}));
put('admin_links', m.adminLinks());
put('admin_tariffs', m.adminTariffs());
put('admin_official_ratios', m.adminOfficialRatios());
for (const s of ['ime', 'codal', 'bazaar']) put('admin_unmapped_' + s, m.adminUnmapped(s));
put('admin_rules', m.adminRules());
put('admin_national_stats', m.adminNationalStats({}));
for (const s of ['bazaar', 'global']) put('admin_prices_' + s, m.adminPrices({ source: s }));
put('admin_collector_runs', m.adminCollectorRuns(50));
put('admin_users', m.adminUsers());

// One bundle file keeps the app target simple; months for matrices are computed on device from prices.
writeFileSync(join(out, 'demo.json'), JSON.stringify(files));
console.log('wrote', Object.keys(files).length, 'responses,', JSON.stringify(files).length, 'bytes');

// Enrich the bundle for the analytics screens (deterministic demo market model; see the script).
import { spawnSync } from 'node:child_process';
const res = spawnSync('python3', [join(root, 'ios', 'tools', 'enrich-demo-data.py'), join(out, 'demo.json')], { stdio: 'inherit' });
if (res.status !== 0) { console.error('enrich-demo-data.py failed'); process.exit(1); }
