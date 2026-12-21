// Typed fetch functions for every endpoint in docs/api-contract.md.
// The real API is the default. Only VITE_USE_MOCK=true (set explicitly, e.g. in
// .env.development.local) routes every call to ./mock.ts instead of the network.
import type * as T from './types';
export type * from './types';

export const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true';

import { ApiError } from './errors';
export { ApiError };

type Query = Record<string, string | number | boolean | null | undefined | string[]>;

export function qs(params: Query): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue;
    p.set(k, Array.isArray(v) ? v.join(',') : String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : '';
}

async function http<R>(method: string, path: string, body?: unknown): Promise<R> {
  const init: RequestInit = { method, credentials: 'same-origin', headers: {} };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)['Content-Type'] = 'application/json';
  }
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, 'ارتباط با سرور برقرار نشد');
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      if (j && typeof j.detail === 'string') detail = j.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as R;
  return (await res.json()) as R;
}

// The mock module is loaded lazily so it never ships in a real-API build path.
type MockModule = typeof import('./mock');
let mockPromise: Promise<MockModule> | null = null;
function mock(): Promise<MockModule> {
  mockPromise ??= import('./mock');
  return mockPromise;
}

function call<R>(real: () => Promise<R>, fake: (m: MockModule) => R | Promise<R>): Promise<R> {
  if (!USE_MOCK) return real();
  return mock().then(async (m) => {
    await m.delay();
    return fake(m);
  });
}

// ---- Session
export const login = (body: T.LoginRequest) =>
  call(() => http<T.Me>('POST', '/login', body), (m) => m.login(body));
export const logout = () => call(() => http<T.OkResponse>('POST', '/logout'), (m) => m.logout());
export const getMe = () => call(() => http<T.Me>('GET', '/me'), (m) => m.me());
export const changePassword = (body: T.PasswordChange) =>
  call(() => http<T.OkResponse>('POST', '/me/password', body), (m) => m.changePassword(body));

/**
 * True when the server does not have this route at all (an older server): FastAPI answers 404
 * «مسیر یافت نشد.» for an unknown path and 405 when only the SPA's GET catch-all matches it.
 * A 404 with any other detail (e.g. «no such value») is a real answer of an existing route.
 */
export function isMissingRoute(e: unknown): boolean {
  if (!(e instanceof ApiError)) return false;
  if (e.status === 405) return true;
  return e.status === 404 && /^(مسیر یافت نشد\.?|Not Found)$/.test(e.message.trim());
}

// ---- Meta
export const getMeta = () => call(() => http<T.Meta>('GET', '/meta'), (m) => m.meta());

// ---- Overview
export interface OverviewParams {
  source: string;
  ref: string;
  method: string;
  unit: string;
}
export const getOverview = (p: OverviewParams) =>
  call(() => http<T.Overview>('GET', `/overview${qs({ ...p })}`), (m) => m.overview(p));

// ---- Series
export interface PricesParams {
  products: string[];
  source: string;
  unit: string;
  grain: T.Grain;
  from?: string;
  to?: string;
  /** IME only; sent only when not the default `headline`, so older servers see the same request as before. */
  settlement?: 'headline' | 'cash' | 'credit' | 'split';
}
export const getPrices = (p: PricesParams) =>
  call(() => http<T.PriceSeriesResponse>('GET', `/series/prices${qs({ ...p })}`), (m) => m.prices(p));

export interface FxParams {
  grain: T.Grain;
  from?: string;
  to?: string;
}
export const getFx = (p: FxParams) =>
  call(() => http<T.FxResponse>('GET', `/fx${qs({ ...p })}`), (m) => m.fx(p));

// ---- Ratios
export interface RatiosRefParams {
  source: string;
  ref: string;
  products?: string[];
  from?: string;
  to?: string;
}
export const getRatiosRef = (p: RatiosRefParams) =>
  call(() => http<T.RatiosRefResponse>('GET', `/ratios/ref${qs({ ...p })}`), (m) => m.ratiosRef(p));

export interface MatrixParams {
  ym: string;
  source: string;
}
export const getRatioMatrix = (p: MatrixParams) =>
  call(() => http<T.RatioMatrixResponse>('GET', `/ratios/matrix${qs({ ...p })}`), (m) => m.ratioMatrix(p));

export interface PairParams {
  a: string;
  b: string;
  source_a: string;
  source_b: string;
  from?: string;
  to?: string;
}
export const getRatioPair = (p: PairParams) =>
  call(() => http<T.RatioPairResponse>('GET', `/ratios/pair${qs({ ...p })}`), (m) => m.ratioPair(p));

// ---- Margins
export interface MarginsParams {
  method: string;
  unit: string;
  source: string;
  from?: string;
  to?: string;
}
export const getMargins = (p: MarginsParams) =>
  call(() => http<T.MarginsResponse>('GET', `/margins${qs({ ...p })}`), (m) => m.margins(p));

// ---- Balance
export const getBalance = (product: string) =>
  call(() => http<T.BalanceResponse>('GET', `/balance${qs({ product })}`), (m) => m.balance(product));

// ---- Codal
export const getCodalBillet = (p: { from?: string; to?: string }) =>
  call(() => http<T.CodalBilletResponse>('GET', `/codal/billet${qs(p)}`), (m) => m.codalBillet(p));
export const getCodalCompany = (ticker: string) =>
  call(() => http<T.CodalCompanyResponse>('GET', `/codal/company${qs({ ticker })}`), (m) => m.codalCompany(ticker));
export const getCodalLetters = (p: { ticker?: string; status?: string }) =>
  call(() => http<T.CodalLetter[]>('GET', `/codal/letters${qs(p)}`), (m) => m.codalLetters(p));

// ---- Data quality and provenance (any logged-in user)
export const getQuality = () => call(() => http<T.Quality>('GET', '/quality'), (m) => m.quality());

/** Query string of a ProvRef: its fields are exactly the parameters of /api/provenance. */
export function provQuery(ref: T.ProvRef): string {
  return qs({ ...ref, instrument: ref.instrument == null ? undefined : String(ref.instrument) });
}
export const getProvenance = (ref: T.ProvRef) =>
  call(() => http<T.Provenance>('GET', `/provenance${provQuery(ref)}`), (m) => m.provenance(ref));

// ---- Global market series
export const globalSeries = {
  list: () => call(() => http<T.GlobalSeriesItem[]>('GET', '/global/series'), (m) => m.globalSeriesList()),
  detail: (code: string, p: { instrument?: number; from?: string; to?: string } = {}) =>
    call(
      () => http<T.GlobalSeriesDetail>('GET', `/global/series/${encodeURIComponent(code)}${qs({ ...p })}`),
      (m) => m.globalSeriesDetail(code, p),
    ),
};

export const adminGlobal = {
  templateUrl: '/api/admin/global/template',
  importFile: (p: { file: File; preset: string; dry_run: boolean; date_order?: string; note?: string }) => {
    const fd = new FormData();
    fd.append('file', p.file);
    fd.append('preset', p.preset);
    fd.append('dry_run', String(p.dry_run));
    if (p.date_order) fd.append('date_order', p.date_order);
    if (p.note) fd.append('note', p.note);
    return call(() => http<T.GlobalImportResult>('POST', '/admin/global/import', fd), (m) => m.adminGlobalImport(p));
  },
  manual: (p: T.GlobalManualEntry) => {
    const fd = new FormData();
    fd.append('instrument_id', String(p.instrument_id));
    fd.append('date', p.date);
    fd.append('value', p.value);
    fd.append('note', p.note);
    fd.append('evidence', p.evidence);
    fd.append('dry_run', String(p.dry_run));
    return call(() => http<T.GlobalImportResult>('POST', '/admin/global/manual', fd), (m) => m.adminGlobalManual(p));
  },
  imports: () => call(() => http<T.GlobalImportRow[]>('GET', '/admin/global/imports'), (m) => m.adminGlobalImports()),
  revisions: (status: string) =>
    call(() => http<T.GlobalRevision[]>('GET', `/admin/global/revisions${qs({ status })}`), (m) => m.adminGlobalRevisions(status)),
  decide: (id: number, accept: boolean) =>
    call(
      () => http<T.GlobalRevision>('POST', `/admin/global/revisions/${id}/${accept ? 'accept' : 'reject'}`),
      (m) => m.adminGlobalDecide(id, accept),
    ),
};

// ---- Data admin: sources, backup + reset, re-collect, own files (role editor)
export const dataAdmin = {
  sources: () => call(() => http<T.DataSourceRow[]>('GET', '/admin/data/sources'), (m) => m.dataSources()),
  setAuto: (source: string, auto: boolean) =>
    call(() => http<T.DataSourceRow>('PUT', `/admin/data/sources/${encodeURIComponent(source)}`, { auto }), (m) => m.dataSetAuto(source, auto)),
  reset: (source: string, confirm: string) =>
    call(() => http<T.DataResetResult>('POST', '/admin/data/reset', { source, confirm }), (m) => m.dataReset(source, confirm)),
  recollect: (source: string, from?: string) =>
    call(() => http<T.DataJob>('POST', '/admin/data/recollect', from ? { source, from } : { source }), (m) => m.dataRecollect(source, from)),
  jobs: () => call(() => http<T.DataJob[]>('GET', '/admin/data/jobs'), (m) => m.dataJobs()),
  imports: (source?: string) => call(() => http<T.DataImportRecord[]>('GET', `/admin/data/imports${qs({ source })}`), (m) => m.dataImports(source)),
  cancelJob: (id: string) =>
    call(() => http<T.DataJob>('POST', `/admin/data/jobs/${encodeURIComponent(id)}/cancel`), (m) => m.dataCancelJob(id)),
  templateUrl: (source: string) => `/api/admin/data/template${qs({ source })}`,
  importFile: (source: string, file: File, dryRun: boolean) => {
    const fd = new FormData();
    fd.append('file', file);
    return call(
      () => http<T.DataImportResult>('POST', `/admin/data/import${qs({ source, dry_run: dryRun })}`, fd),
      (m) => m.dataImport(source, file, dryRun),
    );
  },
};

// ---- Admin
export const admin = {
  links: () => call(() => http<T.AdminLink[]>('GET', '/admin/links'), (m) => m.adminLinks()),
  updateLink: (code: string, body: T.LinkUpdate) =>
    call(() => http<T.AdminLink>('PUT', `/admin/links/${encodeURIComponent(code)}`, body), (m) => m.adminUpdateLink(code, body)),

  tariffs: () => call(() => http<T.Tariff[]>('GET', '/admin/tariffs'), (m) => m.adminTariffs()),
  addTariff: (body: T.TariffCreate) =>
    call(() => http<T.Tariff>('POST', '/admin/tariffs', body), (m) => m.adminAddTariff(body)),
  deleteTariff: (id: number) =>
    call(() => http<T.OkResponse>('DELETE', `/admin/tariffs/${id}`), (m) => m.adminDeleteTariff(id)),

  officialRatios: () =>
    call(() => http<T.OfficialRatioRow[]>('GET', '/admin/official-ratios'), (m) => m.adminOfficialRatios()),
  addOfficialRatio: (body: T.OfficialRatioCreate) =>
    call(() => http<T.OfficialRatioRow>('POST', '/admin/official-ratios', body), (m) => m.adminAddOfficialRatio(body)),
  deleteOfficialRatio: (id: number) =>
    call(() => http<T.OkResponse>('DELETE', `/admin/official-ratios/${id}`), (m) => m.adminDeleteOfficialRatio(id)),

  unmapped: (source: string) =>
    call(() => http<T.UnmappedName[]>('GET', `/admin/mapping/unmapped${qs({ source })}`), (m) => m.adminUnmapped(source)),
  rules: (source?: string) =>
    call(() => http<T.MappingRule[]>('GET', `/admin/mapping/rules${qs({ source })}`), (m) => m.adminRules(source)),
  addRule: (body: T.MappingRuleCreate) =>
    call(() => http<T.MappingRuleResult>('POST', '/admin/mapping/rules', body), (m) => m.adminAddRule(body)),
  deleteRule: (id: number) =>
    call(() => http<T.MappingRuleDeleteResult>('DELETE', `/admin/mapping/rules/${id}`), (m) => m.adminDeleteRule(id)),

  nationalStats: (p: { product?: string; year?: number }) =>
    call(() => http<T.NationalStat[]>('GET', `/admin/national-stats${qs(p)}`), (m) => m.adminNationalStats(p)),
  saveNationalStats: (rows: T.NationalStatInput[]) =>
    call(() => http<T.OkResponse>('POST', '/admin/national-stats', rows), (m) => m.adminSaveNationalStats(rows)),
  uploadNationalStats: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return call(() => http<T.UploadResult>('POST', '/admin/national-stats/upload', fd), (m) => m.adminUpload(file));
  },
  approveNationalStats: (ids: number[]) =>
    call(() => http<T.OkResponse>('POST', '/admin/national-stats/approve', { ids }), (m) => m.adminApproveNational(ids)),
  unapproveNationalStats: (ids: number[]) =>
    call(() => http<T.OkResponse>('POST', '/admin/national-stats/unapprove', { ids }), (m) => m.adminUnapproveNational(ids)),
  deleteNationalStat: (id: number) =>
    call(() => http<T.OkResponse>('DELETE', `/admin/national-stats/${id}`), (m) => m.adminDeleteNational(id)),

  prices: (p: { source: string; product?: string }) =>
    call(() => http<T.ManualPrice[]>('GET', `/admin/prices${qs(p)}`), (m) => m.adminPrices(p)),
  addPrices: (rows: T.ManualPriceInput[]) =>
    call(() => http<T.OkResponse>('POST', '/admin/prices', rows), (m) => m.adminAddPrices(rows)),
  deletePrice: (id: number) =>
    call(() => http<T.OkResponse>('DELETE', `/admin/prices/${id}`), (m) => m.adminDeletePrice(id)),
  uploadPrices: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return call(() => http<T.UploadResult>('POST', '/admin/prices/upload', fd), (m) => m.adminUpload(file));
  },

  collectorRuns: (limit = 50) =>
    call(() => http<T.CollectorRun[]>('GET', `/admin/collector-runs${qs({ limit })}`), (m) => m.adminCollectorRuns(limit)),

  users: () => call(() => http<T.AdminUser[]>('GET', '/admin/users'), (m) => m.adminUsers()),
  addUser: (body: T.UserCreate) =>
    call(() => http<T.AdminUser>('POST', '/admin/users', body), (m) => m.adminAddUser(body)),
  updateUser: (id: number, body: T.UserUpdate) =>
    call(() => http<T.AdminUser>('PUT', `/admin/users/${id}`, body), (m) => m.adminUpdateUser(id, body)),
};
