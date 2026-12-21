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
  /** IME headline settlement group of the product (contract «IME settlement split»). */
  ime_settlement?: 'cash' | 'credit' | string;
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
/** IME «نوع تسویه» group: cash-paid lots, credit-allowed lots, or old trades without the field. */
export type Settlement = 'cash' | 'credit' | 'unknown';
export interface PriceSeries extends Series {
  volume?: Num[];
  /** IME only (newer servers): the settlement group of this line. */
  settlement?: Settlement | string;
  settlement_fa?: string;
  headline?: boolean;
}
export interface SeriesBreak {
  x: string;
  reason_fa: string;
}
export interface PriceSeriesResponse {
  x: string[];
  unit: Unit;
  grain: Grain;
  series: PriceSeries[];
  /** Where unlabelled IME history ends (newer servers). */
  breaks?: SeriesBreak[];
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

// ---- Password (contract: «Data admin … password»)
export interface PasswordChange {
  current: string;
  new: string;
}

// ---- Data quality (contract: «Mobile: data quality, provenance, opportunities, game»)
/** `ok` / `warn` / `fail`, `empty` for a source without data; `skipped` for an audit check. Unknown values are shown as text. */
export type QualityStatus = 'ok' | 'warn' | 'fail' | 'empty' | 'skipped';
export interface QualityRun {
  at: string | null; // ISO, UTC
  status: string;
  rows: number;
  collector?: string;
  window?: string;
}
export interface QualityIssue {
  level: string; // warn | fail
  code: string; // stale, gap, outlier, parser_drift, refetch_diff, rate_mismatch, identity, unmapped, thin, cooldown, format, run_failed
  message_fa: string;
  detail: Record<string, unknown>;
}
export interface QualitySource {
  source: string;
  name_fa: string;
  status: string;
  last_date: string | null;
  last_run: QualityRun | null;
  last_success?: QualityRun | null;
  summary_fa: string;
  issues: QualityIssue[];
  threshold_days?: number;
}
export interface CompletenessRow {
  source: string;
  key: string;
  name_fa: string;
  first: string | null;
  last: string | null;
  expected: number;
  present: number;
  pct: Num;
  /** At most 24 months, most recent first. */
  missing: string[];
  missing_count?: number;
  unit?: 'month' | 'day' | string;
  active?: boolean;
}
export interface CodalBackfillRow {
  ticker: string;
  name_fa: string;
  first: string | null;
  expected: number;
  resolved: number;
  queued: number;
  failed: number;
  needs_review: number;
  identity: string; // confirmed | mismatch | unknown
  codal_name: string | null;
  tracked?: boolean;
  letters?: number;
  deferred?: number;
  last?: string | null;
}
export interface AuditCheck {
  source: string;
  check: string;
  status: string; // ok | warn | fail | skipped
  message_fa: string;
  counts: Record<string, unknown>;
  samples: Record<string, unknown>[];
  reason?: string;
}
export interface Audit {
  run_at: string;
  refetch: number;
  checks: AuditCheck[];
}
export interface Quality {
  generated_at: string;
  overall: string;
  today?: string;
  sources: QualitySource[];
  completeness: CompletenessRow[];
  codal_backfill: CodalBackfillRow[];
  audit: Audit | null;
}

// ---- Provenance
export type ProvKind = 'price' | 'fx' | 'codal' | 'ratio' | 'margin' | 'global';
/** Points at the evidence behind one number; its fields are the query parameters of /api/provenance. */
export interface ProvRef {
  kind: ProvKind | string;
  product?: string;
  source?: string;
  ym?: string;
  day?: string;
  fx?: string;
  ticker?: string;
  market?: string;
  ref?: string;
  b?: string;
  source_b?: string;
  link?: string;
  method?: string;
  metric?: string;
  series?: string;
  instrument?: number | string;
  /** IME price: `cash`, `credit`, `unknown` (default: the product's headline group). */
  settlement?: string;
}
export interface ProvComponent {
  label_fa: string;
  value: Num;
  unit: string;
  ref: ProvRef | null;
  role?: string;
  tons_per_ton?: number;
  detail?: Record<string, Num>;
}
export interface ProvLink {
  label_fa: string;
  url: string | null;
}
export interface ImeTradeRow {
  date: string;
  symbol: string | null;
  goods_name: string | null;
  producer: string | null;
  contract_type: string | null;
  qty: Num;
  price: Num;
  value_rial: Num;
  /** IME's own «نوع تسویه» text (newer servers). */
  settlement?: string | null;
  /** Rows from an own-file import. */
  import_id?: number | null;
  file_name?: string | null;
  row_ref?: string | null;
}
/** Files behind evidence rows that came from own-file imports. */
export interface EvidenceFile {
  import_id: number;
  file_name: string;
  sha256: string | null;
  imported_by: string | null;
  imported_at: string | null;
}
export interface OtherGroup {
  settlement: string;
  settlement_fa: string;
  price: Num;
  qty_total: Num;
  count: number;
}
export interface CodalEvidenceRow {
  raw_name: string;
  product: string | null;
  market: string;
  sales_qty: Num;
  amount: Num;
  rate: Num;
  check_note: string | null;
  ticker?: string;
}
export interface ManualEvidenceRow {
  date: string;
  value: Num;
  currency: string | null;
  basis: string | null;
  location: string | null;
  note: string | null;
  price?: Num;
}
export interface GlobalEvidenceRow {
  date: string;
  value: Num;
  currency: string | null;
  fx_rate: Num;
  fx_basis: string;
  rial: Num;
  used: boolean;
  corrected: boolean;
  file_name: string | null;
  import_id: number | null;
  row_ref: string | null;
}
export interface ImportFileRevision {
  value: Num;
  recorded_at: string | null;
  status: string;
  import_id: number | null;
  revision?: number;
  corrected?: boolean;
  decided_by?: string | null;
}
export type ProvEvidence =
  | { type: 'ime_trades'; count: number; shown: number; qty_total: Num; rows: ImeTradeRow[]; files?: EvidenceFile[] }
  | { type: 'codal_letter'; tracing_no: number | null; title: string | null; publish_dt: string | null; url: string | null; is_amendment: boolean; rows: CodalEvidenceRow[] }
  | { type: 'fx_days'; rows: { date: string; value: Num }[] }
  | { type: 'manual'; rows: ManualEvidenceRow[]; entries?: { username: string | null; action: string; at: string | null; detail: string | null }[] }
  | { type: 'global_series'; series: string; instrument: number; symbol: string; provider: string; bate: string; unit: string; attribution: string | null; derived: boolean; count: number; rows: GlobalEvidenceRow[] }
  | {
      type: 'import_file';
      file_name: string | null;
      sha256: string | null;
      preset: string | null;
      imported_by: string | null;
      imported_at: string | null;
      row_ref: string | number | null;
      revisions?: ImportFileRevision[];
      evidence_file?: { name: string | null; sha256: string | null } | null;
      kind?: string | null;
      source_url?: string | null;
      import_id?: number | null;
      /** Own-file imports of /api/admin/data/import (row number in the file). */
      row?: number | null;
      source?: string | null;
      /** Own-file imports: the usual evidence type (ime_trades, fx_days, codal_letter), whose fields and rows are kept. */
      source_type?: string | null;
      files?: EvidenceFile[];
      [k: string]: unknown;
    }
  | { type: 'computed'; rows: unknown[] };
export interface Provenance {
  kind: string;
  title_fa: string;
  value: Num;
  unit: string;
  method_fa: string;
  source: { code: string; name_fa: string; url: string | null };
  period: { ym: string | null; from: string | null; to: string | null; day: string | null };
  updated_at: string | null;
  evidence: ProvEvidence | { type: string; [k: string]: unknown };
  components: ProvComponent[];
  links: ProvLink[];
  attribution?: string | null;
  spec?: GlobalSpec | null;
  ref?: ProvRef;
  fallback?: LinkFallback[] | null;
  /** IME price: the other settlement group for the same period, or null. */
  other_group?: OtherGroup | null;
}

// ---- Global market series
export interface GlobalSpec {
  effective_from: string | null; // Gregorian ISO date
  effective_from_jalali?: string | null;
  text: string | null;
  fe_pct: Num;
  moisture_pct: Num;
  notice_url?: string | null;
}
export interface GlobalInstrument {
  id: number;
  provider: string;
  symbol: string;
  bate: string;
  calc_type: string;
  currency: string;
  uom: string | null;
  basis: string | null;
  frequency: string | null;
  attribution: string | null;
  spec: GlobalSpec | null;
  provider_fa?: string | null;
  unit?: string;
  publish_weekday?: number | null;
  description?: string | null;
  status?: string | null;
  primary?: boolean;
  replaces?: string | null;
  code_public?: boolean;
  verify?: boolean;
  verify_note?: string | null;
  last_date?: string | null;
  count?: number;
  pending?: number;
}
export interface GlobalLatest {
  date: string;
  value: number;
  unit: string;
  instrument: number;
  gdate?: string;
  corrected?: boolean;
}
export interface GlobalSeriesItem {
  code: string;
  name_fa: string;
  name_en: string | null;
  product: string | null;
  unit_display: string | null;
  primary: GlobalInstrument | null;
  instruments: GlobalInstrument[];
  latest: GlobalLatest | null;
  stale: boolean;
  chain?: boolean;
  rank?: number | null;
  p1?: boolean;
  note?: string | null;
}
export interface GlobalBreak {
  date: string;
  from_spec: string | null;
  to_spec: string | null;
  notice_url: string | null;
  gdate?: string;
}
export interface GlobalSeriesDetail {
  code: string;
  instrument: GlobalInstrument;
  x: string[];
  values: number[];
  gdates: string[];
  breaks: GlobalBreak[];
  corrected: string[];
  attribution: string | null;
  name_fa?: string;
  name_en?: string | null;
  unit?: string;
  preliminary?: string[];
  pending?: string[];
}
export type GlobalPreset = 'platts_excel' | 'fastmarkets_excel' | 'generic' | 'world_bank_pink_sheet' | 'fred_csv' | 'ecb_csv';
export interface GlobalImportPreviewRow {
  row_ref: string | number | null;
  series: string | null;
  symbol: string | null;
  bate: string | null;
  date: string | null;
  value: Num;
  status: string; // new | unchanged | revised | rejected
  instrument_id?: number | null;
  gdate?: string | null;
  old_value?: Num;
  corrected?: boolean;
  message_fa?: string | null;
}
export interface GlobalImportResult {
  import_id: number | null;
  dry_run: boolean;
  preset: string;
  sha256: string;
  rows: number;
  inserted: number;
  unchanged: number;
  revised: number;
  rejected: number;
  skipped?: number;
  unknown_symbols: string[];
  problems: { row_ref: string | number | null; message_fa: string }[];
  preview: GlobalImportPreviewRow[];
}
export interface GlobalImportRow {
  id: number;
  file_name: string | null;
  sha256: string | null;
  preset: string | null;
  provider: string | null;
  imported_by: string | null;
  imported_at: string | null;
  inserted: number;
  unchanged: number;
  revised: number;
  rejected: number;
  kind?: string | null;
  rows?: number | null;
  skipped?: number | null;
  status?: string | null;
  source_url?: string | null;
  evidence_file?: { name: string | null; sha256: string | null } | null;
}
export interface GlobalRevision {
  id: number;
  series: string;
  instrument: { id: number; provider: string; symbol: string; bate: string; calc_type: string };
  date: string;
  old_value: Num;
  new_value: Num;
  change_pct: Pct;
  corrected: boolean;
  import_id: number | null;
  recorded_at: string | null;
  gdate?: string;
  status?: string;
  revision?: number;
  decided_by?: string | null;
}
export interface GlobalManualEntry {
  instrument_id: number;
  date: string;
  value: string;
  note: string;
  evidence: File;
  dry_run: boolean;
}

// ---- Data admin: sources, backup + reset, re-collect, own files
export type DataSourceCode = 'ime' | 'codal' | 'fx' | 'global' | 'manual';
export type JobStatus = 'queued' | 'running' | 'done' | 'stopped' | 'failed';
export interface DataJob {
  id: string;
  source: string;
  from: string | null;
  status: JobStatus | string;
  progress: { done: number; total: number | null; unit: string } | null;
  rows: number | null;
  started_at: string | null;
  finished_at: string | null;
  message: string | null;
  next_try_at: string | null;
  requested_by?: string | null;
  requested_at?: string | null;
  to?: string | null;
}
export interface DataSourceRow {
  source: DataSourceCode | string;
  name_fa: string;
  rows: number;
  first: string | null;
  last: string | null;
  raw_files: number;
  raw_bytes: number;
  last_run: { collector: string; status: string; finished_at: string | null; message: string | null; window?: string | null; started_at?: string | null } | null;
  auto: boolean;
  job: DataJob | null;
  /** Row count per table of the source. */
  tables?: Record<string, number>;
  /** Own files imported (for `global`: the non-collector imports). */
  imports?: number;
  raw_sources?: string[];
}
export interface DataResetResult {
  ok: boolean;
  backup: string;
  deleted: Record<string, number>;
  raw_files_moved?: number;
  at?: string;
}
/** One IME trade as the import compares it (file row or stored row). */
export interface ImeCompareRow {
  symbol: string | null;
  goods_name: string | null;
  producer: string | null;
  contract_type: string | null;
  qty: Num;
  price_avg: Num;
  offered: Num;
  row?: number;
  report_pk?: number | null;
  origin?: 'api' | 'file' | string;
}
export interface ImeCompareDay {
  date: string;
  group: string;
  origin: 'api' | 'file' | string;
  file_rows: number;
  db_rows: number;
  equal: number;
  different: { file: ImeCompareRow; db: ImeCompareRow; fields: string[] }[];
  only_in_file: ImeCompareRow[];
  only_in_db: ImeCompareRow[];
}
export interface ImeImportDay {
  date: string;
  group: string;
  action: 'insert' | 'compare' | string;
  rows: number;
  origin?: string;
  message_fa?: string;
}
export interface DataImportRecord {
  id: number;
  source: string;
  file_name: string;
  sha256: string;
  layout: string | null;
  imported_by: string | null;
  imported_at: string | null;
  rows: number;
  inserted: number;
  updated: number;
  unchanged: number;
  skipped: number;
}
export interface DataImportResult {
  dry_run: boolean;
  file: { name: string; sha256: string; rows: number };
  inserted: number;
  updated: number;
  unchanged: number;
  skipped: number;
  errors: { row: number | null; message_fa: string }[];
  preview: Record<string, unknown>[];
  detected?: { layout?: string | null; columns?: Record<string, unknown>; format?: string; sheet?: string | null; header_row?: number | null } | null;
  source?: string;
  import_id?: number | null;
  /** All errors; `errors` lists at most 200. */
  errors_total?: number;
  warnings?: string[];
  // IME trade report
  chain_rows?: number;
  products?: Record<string, { rows: number; benchmark_trades: number; benchmark_tons: Num }>;
  outside_chain?: { goods_name: string; rows: number; reason: string }[];
  days?: ImeImportDay[];
  compare?: ImeCompareDay[];
  replaced_codal_rows?: number;
}
