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
