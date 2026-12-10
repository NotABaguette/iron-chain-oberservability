// Response and request types for every endpoint in docs/api-contract.md.
// Months are Jalali "1405/08" strings, days "1405/08/30". Missing values are null.

export type Role = 'viewer' | 'editor';
export type Unit = 'rial' | 'usd';
export type SourceCode = 'ime' | 'codal' | 'bazaar' | 'global';
export type RefCode = 'codal_domestic' | 'codal_export' | 'codal_blend' | 'ime_billet';
export type EnergyMethod = 'norm' | 'actual';
export type Grain = 'month' | 'day';
export type FreshnessStatus = 'ok' | 'stale' | 'empty';
export type Num = number | null;
/** Contract convention: every `*_pct` field is a percentage (24.0 = 24%); ratios are fractions. */
export type Pct = Num;
export type ParseStatus = 'pending' | 'parsed' | 'needs_review' | 'failed' | 'deferred';

// ---- Session
export interface Me {
  username: string;
  role: Role;
}
export interface LoginRequest {
  username: string;
  password: string;
}
export interface OkResponse {
  ok: boolean;
}

// ---- Meta
export interface Product {
  code: string;
  name_fa: string;
  stage: string;
  sort_order: number;
}
export interface LinkInput {
  product: string;
  tons_per_ton: number;
}
export interface ChainLink {
  code: string;
  name_fa: string;
  output: string;
  inputs: LinkInput[];
  gas_m3: number;
  elec_kwh: number;
}
export interface Company {
  ticker: string;
  name_fa: string;
  profile: string; // "integrated" | "single_step" ...
}
export interface Source {
  code: string;
  name_fa: string;
}
export interface Freshness {
  source: string; // ime, codal, fx, bazaar, global, national
  name_fa: string;
  last_date: string | null;
  status: FreshnessStatus;
}
export interface Meta {
  products: Product[];
  links: ChainLink[];
  companies: Company[];
  sources: Source[];
  freshness: Freshness[];
  months: { min: string; max: string };
}

// ---- Overview
export interface OfficialRatio {
  min_pct: Num;
  max_pct: Num;
  ref_product: string;
}
export interface OverviewNode {
  product: string;
  name_fa: string;
  stage: string;
  price: Num;
  price_ym: string | null;
  change_pct: Num; // percent, e.g. 3.1
  ratio_to_ref: Num; // fraction, e.g. 0.231
  official: OfficialRatio | null;
  last_week_price: Num;
  last_week_date: string | null;
  volume: Num;
}
export interface OverviewLink {
  code: string;
  name_fa: string;
  output: string;
  inputs: LinkInput[];
  spread: Num;
  energy_cost: Num;
  margin: Num;
  margin_pct: Pct; // percent, e.g. 24.0
  ym: string | null;
  /** Products of this link priced from another source in month `ym` (absent on older backends). */
  fallback?: LinkFallback[];
  /** Product codes without a usable price when the link has no spread (`ym` null). */
  missing?: string[];
}
/** A chain-link product priced from a source other than the chosen one. */
export interface LinkFallback {
  product: string;
  source: string;
}
export interface MarginFallback extends LinkFallback {
  /** Number of months of the returned range that used this fallback. */
  months: number;
}
export interface Overview {
  ym: string | null;
  unit: Unit;
  ref: { code: RefCode; name_fa: string; value: Num; ym: string | null };
  fx: { free: Num; nima: Num; date: string | null };
  nodes: OverviewNode[];
  links: OverviewLink[];
}

// ---- Series
export interface Series {
  key: string;
  name_fa: string;
  data: Num[];
}
export interface PriceSeries extends Series {
  volume?: Num[];
}
export interface PriceSeriesResponse {
  x: string[];
  unit: Unit;
  grain: Grain;
  series: PriceSeries[];
}
export interface FxResponse {
  x: string[];
  series: Series[]; // keys: free, nima, gap_pct
}

// ---- Ratios
export interface RatioBand {
  product: string;
  ref_product: string;
  min_pct: Num;
  max_pct: Num;
  from: string;
  to: string | null;
  note: string | null;
}
export interface RatiosRefResponse {
  x: string[];
  ref: { code: string; name_fa: string };
  series: Series[];
  bands: RatioBand[];
}
export interface RatioMatrixResponse {
  ym: string;
  products: { code: string; name_fa: string }[];
  matrix: Num[][];
}
export interface RatioPairResponse {
  x: string[];
  series: Series[];
}

// ---- Margins
export interface MarginLinkSeries {
  code: string;
  name_fa: string;
  output: string;
  spread: Num[];
  energy: Num[];
  margin: Num[];
  margin_pct: Pct[]; // percent of the output price, e.g. 24.0
  /** Per product priced from another source: how many months of the range used it (absent on older backends). */
  fallback?: MarginFallback[];
}
export interface CalibrationRow {
  ticker: string;
  name_fa: string;
  ym: string;
  k: Num;
  flag: boolean;
}
export interface MarginsResponse {
  x: string[];
  unit: Unit;
  method: EnergyMethod;
  links: MarginLinkSeries[];
  calibration: CalibrationRow[];
  caveats: string[];
}

// ---- Balance
export type BalanceMeasure = 'production' | 'import' | 'export' | 'consumption';
export type YearMap = Record<string, Num[]>; // "1404" -> 12 values (فروردین..اسفند)
export interface BalanceResponse {
  product: string;
  name_fa: string;
  years: number[];
  measures: BalanceMeasure[];
  monthly: Partial<Record<BalanceMeasure, YearMap>>;
  cumulative: Partial<Record<BalanceMeasure, YearMap>>;
  codal: {
    production: YearMap;
    sales: YearMap;
    share_pct: YearMap;
    companies: string[];
  };
  has_national: boolean;
}

// ---- Codal
export interface CodalBilletRow {
  ym: string;
  domestic_rate: Num;
  domestic_qty: Num;
  export_rate: Num;
  export_qty: Num;
  blend_rate: Num;
  usd_free: Num;
  domestic_rate_usd: Num;
  export_rate_usd: Num;
  blend_rate_usd: Num;
  prod_qty: Num;
  tracing_no: number | null;
  url: string | null;
  is_amendment: boolean;
}
export interface CodalBilletResponse {
  x: string[];
  rows: CodalBilletRow[];
}
export interface CodalCompanyProduct {
  raw_name: string;
  product: string | null;
  market: string; // domestic | export
  rate: Num[];
  sales_qty: Num[];
  prod_qty: Num[];
  amount: Num[];
}
export interface CodalCompanyEnergy {
  carrier: string; // gas (m³) | elec (MWh) | water (m³) | other
  qty: Num[];
  /** rial per unit: rial/m³ for gas and water, rial/MWh for electricity */
  rate: Num[];
  amount: Num[];
}
export interface CodalCompanyInput {
  raw_name: string;
  product: string | null;
  qty: Num[];
  rate: Num[];
  amount: Num[];
}
export interface CodalCompanyResponse {
  ticker: string;
  name_fa: string;
  x: string[];
  products: CodalCompanyProduct[];
  energy: CodalCompanyEnergy[];
  inputs: CodalCompanyInput[];
}
export interface CodalLetter {
  tracing_no: number;
  ticker: string;
  title: string;
  period_end: string;
  publish_dt: string;
  is_amendment: boolean;
  parse_status: ParseStatus | string;
  url: string | null;
}

// ---- Admin (row shapes as written in the contract)
export interface AdminLink extends ChainLink {
  id: number;
  note: string | null;
}
export interface LinkUpdate {
  inputs: LinkInput[];
  gas_m3: number;
  elec_kwh: number;
  note?: string | null;
}
export interface Tariff {
  id: number;
  carrier: 'gas' | 'elec';
  ym: string;
  rial_per_unit: number; // gas per m³, electricity per kWh
  note: string | null;
}
export type TariffCreate = Omit<Tariff, 'id'>;
export interface OfficialRatioRow {
  id: number;
  product: string;
  ref_product: string;
  min_pct: Pct;
  max_pct: Pct;
  from: string;
  to: string | null;
  note: string | null;
}
export type OfficialRatioCreate = Omit<OfficialRatioRow, 'id'>;
export interface UnmappedName {
  source: string;
  raw_name: string;
  category: string | null;
  company: string | null;
  count: number;
  last_seen: string | null;
}
export type RuleMarket = 'domestic' | 'export' | 'other';
export interface MappingRule {
  id: number;
  source: string; // ime | codal | bazaar
  category: string | null; // exact, or a prefix ending in *
  pattern: string | null; // regular expression on the normalised name
  company: string | null;
  product: string;
  market: RuleMarket | null;
  is_benchmark: boolean;
  priority: number;
  note: string | null;
}
export type MappingRuleCreate = Omit<MappingRule, 'id'>;
export interface MappingRuleResult {
  id: number;
  mapped_rows: number;
}
export interface MappingRuleDeleteResult {
  mapped_rows: number;
}
export interface NationalStat {
  id: number;
  product: string;
  year: number;
  month: number;
  measure: BalanceMeasure;
  cumulative_value: Num;
  status: 'draft' | 'approved';
  source_note: string | null;
}
export interface NationalStatInput {
  product: string;
  year: number;
  month: number;
  measure: BalanceMeasure;
  cumulative_value: number;
  source_note: string | null;
}
export interface UploadResult {
  rows: number;
  errors: string[];
}
export type Currency = 'IRR' | 'USD';
export type PriceBasis = 'ex_vat' | 'inc_vat';
export interface ManualPrice {
  id: number;
  product: string;
  source: 'bazaar' | 'global';
  date: string;
  price: number;
  currency: Currency;
  basis: PriceBasis;
  location: string | null;
  note: string | null;
}
export type ManualPriceInput = Omit<ManualPrice, 'id'>;
export interface CollectorRun {
  id?: number;
  collector: string;
  window: string;
  status: string; // ok | failed | running ...
  rows: number | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
}
export interface AdminUser {
  id: number;
  username: string;
  role: Role;
  active: boolean;
}
export interface UserCreate {
  username: string;
  password: string;
  role: Role;
}
export interface UserUpdate {
  role: Role;
  active: boolean;
  password?: string;
}
