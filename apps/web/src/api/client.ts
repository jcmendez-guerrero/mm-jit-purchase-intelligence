import i18n from "../i18n";
import type { DataStatus } from "./generated/dto/data_status.v1.schema";
/**
 * Frontend API client communicating with api-bff.
 * Handles cookie session and passes X-CSRF-Token on mutating requests.
 */

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function getCsrfToken(): string | null {
  return csrfToken;
}

export interface UserSession {
  user_id: string;
  /** Display name from the sign-in (feature 021); empty when the identity provider gives none. */
  name?: string;
  email?: string;
  /** Effective roles (admin includes approver, buyer and viewer): use these to show or hide actions. */
  roles: string[];
  /** The roles as assigned, for display only. */
  granted_roles?: string[];
  mfa_auth_time: string;
  csrf_token: string;
}

/** A JSON object whose members are not described by an interface here. */
export type JsonRecord = Record<string, unknown>;

export interface CostRecord {
  /** Null, like the costs and the verification time, for an ERP link that has no cost (status `missing_cost`). */
  id: string | null;
  product_id: number;
  supplier_id: string;
  sku?: string | null;
  version: number | null;
  cost_net: string | null;
  cost_with_recargo: string | null;
  recargo_rate: string | null;
  source: string;
  verified_at: string | null;
  status: string;
  /** Feature 022: the ERP link details; absent from older answers. */
  supplier_reference?: string | null;
  is_preferred?: boolean;
  link_removed_at?: string | null;
}

export interface CostWriteLot {
  sku: string | null;
  lot: string;
  quantity: number;
  unit_cost: string;
}

export interface CostWriteRecord {
  id: string;
  product_id: number;
  supplier_id: string;
  trigger: string;
  proposed_value: string;
  previous_siweb_value: string | null;
  status: string;
  attempts: number;
  last_error: string | null;
  median_cost: string | null;
  lots: CostWriteLot[];
  pvp_used: string | null;
  pvp_age_days?: number | null;
  pvp_source: string;
  margin_before: string | null;
  margin_after: string | null;
  rule_flags: string[];
  tips: { cap: string; cost_at_minimum: string; cost_at_cap: string } | null;
  override: { value: string; reason: string; by: string; at: string | null } | null;
}

export interface LotCostCorrection {
  sku: string;
  supplier_id: string;
  lot: string;
  amount: string;
  includes_recargo: boolean;
  source: "receipt_correction" | "buyer_entry";
}

/** One item of `data_quality_review.v1` as the browser receives it: the product is named by its SKU only (MMI-13). */
export interface ImportErrorItem {
  id: number;
  sku: string | null;
  reason: string;
  quantity: number;
  created_at: string;
  codes: string[];
}

/** One item of `sync_issues_page.v1` (feature 022): a catalogue or stock problem found while collecting from the ERP, by SKU only. */
export interface SyncIssueItem {
  sku: string | null;
  kind: string;
  entity: string;
  code: string;
  first_seen_at: string;
  last_seen_at: string;
}

export interface ServiceLevelEntry {
  scope: string;
  scope_key: string;
  target_level: string;
  updated_by?: string;
}

export interface RolesListing {
  users: Array<UserRoles & { active: boolean; revision: number }>;
  eligible_approvers_count: number;
  valid_roles: string[];
}

export interface RoleMirrorStatus {
  pending: number;
  failed: number;
  sent: number;
  oldest_pending_seconds: number;
  items: Array<{ id: number; user_id: string; status: string; attempts: number; last_error_key: string | null }>;
}


export interface PolicyFields {
  service_level: string | null;
  safety_stock_units: string | null;
  min_units: string | null;
  max_units: string | null;
  replenishment_cadence_days: string | null;
}

export interface PolicySummary {
  scope: string;
  key: string | null;                 // null for a product policy whose SKU left the catalogue
  revision: number;
  in_force: (PolicyFields & { valid_from: string }) | null;
  orphaned?: boolean;
}

/** One rule of a product's effective policy: where the value in force comes from (feature 011). */
export interface EffectiveRule {
  value: string | null;
  source: "default" | "global" | "segment" | "product";
  key: string | null;
  revision: number | null;
  valid_from: string | null;
}

export interface EffectivePolicy {
  sku: string;
  as_of: string;
  rules: Record<"service_level" | "safety_stock_units" | "min_units" | "max_units" | "replenishment_cadence_days", EffectiveRule>;
}

export const AUDIT_SCOPES = ["policy", "budget", "safety_stock", "demand", "forecast", "access"] as const;

export interface PolicyAuditQuery {
  scope?: string;
  outcome?: string;
  from?: string;
  to?: string;
  page?: number;
}

export interface PolicyAuditPage {
  items: PolicyAuditItem[];
  unavailable: string[];
  truncated: string[];
  total: number;
  page: number;
  page_size: number;
}

export interface PolicyAuditItem {
  at: string;
  actor: string;
  action: string;
  entity?: string;
  entity_id?: string;
  before?: unknown;
  after?: unknown;
  outcome: "accepted" | "refused";
  reason_code?: string;
}

export interface PolicyDetail {
  scope: string;
  key: string;
  revision: number;
  current: (PolicyFields & { valid_from: string; revision: number; changed_by: string }) | null;
  history: Array<PolicyFields & { revision: number; valid_from: string; changed_by: string }>;
}

export interface PolicyPreview {
  as_of: string;
  affected_count: number;
  affected: Array<{ sku: string | null; qty_before: number; qty_after: number }>;
  spend_before: string;
  spend_after: string;
  spend_delta: string;
  saved: false;
  /** The last finished forecast run the preview was computed with; a run in progress never changes it. */
  forecast_run_id?: string | null;
}

export const EXCLUSION_REASONS = ["promotion", "closure", "supplier_outage", "bulk_sale", "other"] as const;

export interface DemandExclusion {
  id: number;
  sku: string | null;
  from_day: string;
  to_day: string;
  reason_code: string;
  detail?: string | null;
  active: boolean;
  revision: number;
}

export interface CensoringRule {
  rule: string;
  value: number;
  min: number;
  max: number;
  default: number;
  revision: number;
  scope: "global" | "segment" | "product";
  key: string | null;               // "*" for global, a segment, or the SKU of a product
}

export const CENSORING_SEGMENTS = ["critical", "A", "B", "C", "sparse"] as const;

export interface ForecastParameter {
  key: string;
  value: string;
  default: string;
  min: string;
  max: string;
  kind: string;
  revision: number;
  in_force_revision: number | null;
}

export interface Section<T> {
  ok: boolean;
  data?: T;
  error?: string;
}

export interface PolicyConsole {
  purchasing: Section<{ as_of: string; policies: PolicySummary[]; weekly_budget: string | null; weekly_budget_revision?: number; orphaned?: number }>;
  demand: Section<{ exclusions: DemandExclusion[]; rules: CensoringRule[] }>;
  forecast: Section<{ as_of: string; parameters: ForecastParameter[] }>;
}

export interface StockingSetting {
  sku: string | null;
  stocking_mode: "standard" | "always_stocked" | "on_request";
  min_floor_units: number;
  revision: number;
}

export interface OverrideRequest {
  id: string;
  sku: string | null;
  field: "safety_stock" | "min" | "max";
  recommended_value: number;
  requested_value: number;
  reason: string;
  status: "pending" | "approved" | "rejected" | "reverted";
  requested_by: string;
  decided_by: string | null;
  recommendation_changed: boolean;
  current_recommended?: number | null;
}

export interface EffectiveValue {
  value: number | null;
  source: "recommendation" | "approved_override" | "none";
  request_id: string | null;
}

export interface Recommendation {
  sku: string | null;
  safety_stock: number | null;
  effective?: { safety_stock: EffectiveValue; min: EffectiveValue; max: EffectiveValue };
}

export interface CriticalProduct {
  sku: string | null;
  name: string;
  clinical_critical: boolean;
  variants: number;
}

export interface SegmentHistoryRow {
  changed_at: string;
  abc: string;
  xyz: string;
  pattern: string;
  critical: boolean;
  reason_key: string;
}


export interface SeedDataset {
  id: string;
  version: number;
  name: string;
  status: "uploaded" | "validated" | "active" | "superseded" | "rolled_back" | "rejected";
  origin: "synthetic" | "real";
  uploader: string;
  uploaded_at: string;
  activated_by: string | null;
  activated_at: string | null;
  accepted: number;
  quarantined: number;
  kinds: Record<string, number>;
  validated_by?: string | null;
  rollback_reason_code?: string | null;
  self_activation_reason_code?: string | null;
  /** Free-text details: the server sends them to admins only. */
  rollback_reason_detail?: string | null;
  self_activation_reason_detail?: string | null;
  self_activated?: boolean;
}

/** A reason for a rollback or a self-activation: a choice from a fixed list and an optional short detail (FR-033). */
export interface SeedReason {
  code: string;
  detail?: string | undefined;
}

export interface SeedUpload {
  id: string;
  version: number;
  format: string;
  headers: string[];
  row_count: number;
  suggested_mapping: Record<string, string>;
  missing: string[];
  preview: Array<Record<string, string>>;
  duplicate_of: string | null;
}

export interface SeedValidation {
  id: string;
  origin: string;
  accepted: number;
  quarantined: number;
  kinds: Record<string, number>;
}

export interface SeedQueued {
  id: string;
  queued: true;
  job_id: string;
  rows: number;
  background_over_rows: number;
}

export interface SeedJob {
  id: string;
  dataset_id: string;
  version: number;
  name: string;
  rows: number;
  stage: string;
  state: "queued" | "running" | "done" | "failed";
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  error_key: string | null;
  requested_by: string | null;
}

export interface SeedQuarantineRow {
  row_no: number;
  reason_key: string;
  params: Record<string, unknown>;
}

export interface SeedDryRun {
  dataset_id: string;
  compared_with: string | null;
  rows: { added: number; removed: number; changed: number; unchanged: number };
  variants_gaining_history: number[];
  variants_losing_history: number[];
  skipped_sparse: number[];
  overlap?: { variants: number; days: number };
  backtest: SeedBacktest;
}

export interface SeedBacktest {
  status: "ok" | "insufficient_history";
  basis: string;
  before: { variants: number; windows: number; cost: string };
  after: { variants: number; windows: number; cost: string };
  delta_cost: string | null;
}

export interface MappingInfo {
  mappings: Array<{ id: string; name: string; column_map: Record<string, string> }>;
  fields: string[];
  required: string[];
}


export type StatusCard<T> = { ok: true; data: T } | { ok: false; error: string };

/** Feature 022: collection state of one Siweb data kind (`GET /status/sources` → `sync`). Fixed codes only. */
export interface SyncKindStatus {
  kind: "warehouses" | "products" | "variants" | "movements" | "lots" | "supplier_costs";
  state: "committed" | "partial" | "failed" | "blocked" | "never";
  reason: "contract_drift" | "token_rejected" | "check_required" | "budget" | "few_rows" | "error" | null;
  last_run_at: string | null;
  last_success_at: string | null;
  processed: number | null;
  expected: number | null;
  stored: number;
  known: number;
  in_review: number;
  first_load_done: boolean;
}

export interface AdminStatus {
  freshness: StatusCard<{ stock_snapshots: { latest_day: string | null; rows: number }; movements: { rows: number; quarantined: number; latest_at: string | null }; aggregates: { refreshed_at: string | null }; sync?: SyncKindStatus[] }>;
  import_jobs: StatusCard<{ jobs: SeedJob[] }>;
  model_runs: StatusCard<{ runs: Array<{ id: string; started_at: string; status: string; through_day: string; total: number; eligible: number; dataset_version_id: string | null }> }>;
  policy_history: StatusCard<Array<{ id: string; status: string; sku: string | null; [k: string]: unknown }>>;
  role_mirror: StatusCard<{ pending: number; failed: number; sent: number; oldest_pending_seconds: number }>;
  cost: { budget_eur: number; guardrails: { min_replicas: number; max_replicas: number; job_parallelism: number } };
}

export interface AlertRow {
  id: number;
  condition_key: string;
  subject: string;
  severity: "warning" | "critical";
  state: "open" | "acknowledged" | "closed";
  opened_at: string;
  last_seen_at: string;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  reason_code: string;
}
export interface AlertsListing { items: AlertRow[]; delivery_configured: boolean }
export interface OpsThresholds {
  source_stale_hours: number;
  backup_max_age_hours: number;
  budget_warn_pct: number;
  budget_critical_pct: number;
  mirror_lag_minutes: number;
  alert_repeat_hours: number;
  job_failed_observations: number;
}
export type QueueKind = "mirror" | "import" | "forecast" | "message";
export interface QueueItem {
  kind: QueueKind;
  id: string;
  state: "waiting" | "running" | "succeeded" | "failed" | "dead_lettered";
  attempts: number;
  reason_code: string | null;
  stale?: boolean;
}
export interface AuditRow { id: number; ts: string; actor: string; action: string; entity: string; entity_id: string; outcome: "allowed" | "refused"; reason_code: string | null }
export interface AuditQuery { actor?: string; action?: string; outcome?: "allowed" | "refused" | ""; from?: string; to?: string }
export interface AuditPage { items: AuditRow[]; next_cursor: string | null }
export interface AuditVerify { ok: boolean; checked: number; first_broken_id: number | null }
export interface OpsSummary {
  backup: StatusCard<{ last_success_at: string | null; last_restore_drill_at: string | null; captured_at: string; stale_snapshot: boolean; old: boolean }>;
  cost: StatusCard<{
    currency: "EUR"; budget: string; month_to_date: string; projected: string; partial_month: boolean; captured_at: string; stale_snapshot: boolean;
    projected_pct: string; level: "ok" | "warning" | "critical"; projection_is_estimate: boolean;
    limits?: { min_replicas?: number | null; max_replicas?: number | null; job_parallelism?: number | null } | null;
  }>;
}

export interface ScenarioSummary {
  baseline: { total: string; over_budget: string; lines: number };
  scenario: { total: string; over_budget: string; lines: number; budget: string | null; utilisation: string | null };
  delta_total: string;
  changes: Array<{ sku: string | null; name?: string | null; supplier_before: string | null; supplier_after: string | null; qty_before: number; qty_after: number; reasons: string[] }>;
  binding: Array<{ key: string; params: Record<string, string> }>;
  infeasible: { over_by: string; clinical_critical_skus: Array<string | null> } | null;
  notes: string[];
}

export interface ScenarioDetail {
  id: string;
  name: string;
  status: "computing" | "ready" | "failed" | "promoted";
  parameters: Record<string, unknown>;
  result_hash: string | null;
  input_versions?: { dataset?: string | null; forecast_run?: string | null } & Record<string, unknown>;
  created_by: string;
  created_at: string;
  summary: ScenarioSummary | null;
  results: Array<{ supplier_id: string; supplier_name: string | null; order_total: string; subtotal?: string | null; delivery_charge?: string | null; discount?: string | null; free_delivery?: boolean | null;
    expected_delivery: string | null; budget_utilisation: string | null;
    lines: Array<{ sku: string | null; name?: string | null; qty: number; unit_cost: string; line_total: string; clinical_critical: boolean }> }>;
  sensitivity: Array<{ constraint_key: string; delta: string; cost_impact: string }>;
}

export interface ScenarioListItem {
  id: string;
  name: string;
  status: string;
  created_by: string;
  created_at: string;
  delta_total: string | null;
}

export interface ScenarioRequest {
  name: string;
  budget?: string;
  disabled_suppliers: string[];
  supplier_deltas: Record<string, Record<string, string | number>>;
  service_level_delta: string;
}

export interface DiscountDoc {
  kind: "percent" | "amount";
  basis: "order_value" | "order_units";
  threshold: string;
  value: string;
}

export interface TermsDoc {
  min_order_value: string | null;
  min_qty_for_delivery: number | null;
  free_delivery_threshold: string | null;
  delivery_charge: string | null;
  order_days: number[];
  delivery_schedule: string | null;
  lead_time_days: number | null;
  order_cutoff_time: string | null;
  delivery_weekdays: number[];
  discounts: DiscountDoc[];
  payment_terms_days: number | null;
  preferred: boolean;
  reliability: number | null;
  disabled: boolean;
  valid_to: string | null;
}

export interface TermsHistoryItem {
  version: number;
  valid_from: string;
  valid_to: string | null;
  /** Where the version stands today; older servers omit it. */
  status?: "in_force" | "planned" | "superseded" | "expired";
  source: "erp" | "import" | "manual";
  reason: string | null;
  changed_by: string;
  terms: TermsDoc;
}

export interface SupplierTermsView {
  supplier_id: string;
  version: number;
  current: TermsDoc | null;
  history: TermsHistoryItem[];
}

export interface SupplierSummary {
  id: string;
  name: string;
  terms: TermsDoc | null;
  /** Version of the terms (the If-Match of the terms editor). */
  version: number;
  /** MMI 004: supplier management fields. Older servers omit them. */
  supplier_version?: number;
  status?: "active" | "deactivated";
  classification?: "purchasing" | "non_purchasing" | "unclassified";
  origin?: "platform" | "imported" | "erp";
  erp_link_state?: "none" | "unverified" | "linked" | "pending_link";
  fiscal_type?: "national" | "intracommunity" | "foreign";
  country?: string;
  currency?: string;
  payment_terms_days?: number | null;
  order_channel?: "email" | "phone" | "web" | "other" | null;
  merged_into?: string | null;
}

export interface SupplierInputDoc {
  name: string;
  fiscal_type: string;
  country: string;
  currency: string;
  payment_terms_days?: number | null;
  order_channel?: string | null;
  classification?: string;
}

export interface SupplierLinkRow {
  sku: string | null;
  name: string | null;
  /** Null, like `verified_at`, for an ERP link that has no cost. */
  cost: string | null;
  currency: string;
  cost_source: string;
  includes_recargo: boolean;
  pack_size: number | null;
  min_qty: number | null;
  verified_at: string | null;
  erp_link: "no_link" | "link_without_cost" | "link_with_cost";
  /** Who set the current cost, and (when it is not the ERP's own) the latest ERP cost and the difference; older servers omit them. */
  created_by?: string | null;
  erp_cost?: string | null;
  erp_verified_at?: string | null;
  cost_difference?: string | null;
  cost_difference_pct?: string | null;
  /** A cost in another currency: its euro equivalent, the rate used and its day, or why there is none (ok / missing / stale); null for euro costs. */
  fx_state?: "ok" | "missing" | "stale" | null;
  eur_equivalent?: string | null;
  fx_rate?: string | null;
  fx_date?: string | null;
}

/** What happened to one product of a bulk assignment; older servers send only the totals. */
export interface BulkApplyRow {
  sku: string;
  outcome: "linked" | "already_linked" | "conflict_skipped" | "no_cost";
}

export interface BulkApplyResult {
  changed: number;
  skipped_conflicts: number;
  no_cost: number;
  rows?: BulkApplyRow[];
}

export interface LinkInputDoc {
  cost?: string;
  includes_recargo?: boolean;
  cost_source?: "manual" | "inventory_export";
  pack_size?: number;
  min_qty?: number;
}

export interface DeactivationPreview {
  deactivated: boolean;
  open_proposal_lines: number;
  lines: Array<{ proposal_id: string; sku: string | null }>;
}

export interface BulkPreview {
  batch_id: string;
  matched: number;
  new: number;
  existing: number;
  conflicts: number;
  conflict_skus: string[];
  unknown: string[];
  expires_at: string;
}

export interface BulkFileResult {
  groups: Record<string, string[]>;
  errors: Array<{ row: number; code: string }>;
  rows: number;
}

export interface SupplierReviewItem {
  id: string;
  kind: string;
  supplier_id: string | null;
  detail: string;
  status: string;
  created_at: string;
}

export interface OverrideDoc {
  pack_multiple: number | null;
  min_qty_units: number | null;
  lead_time_days: number | null;
  payment_terms_days: number | null;
  preferred: boolean | null;
  reliability: number | null;
  disabled: boolean | null;
}

export interface EffectiveTerms {
  lead_time_days: number;
  pack_multiple: number | null;
  min_qty_units: number | null;
  payment_terms_days: number | null;
  preferred: boolean;
  reliability: number | null;
  disabled: boolean;
  sources: Record<string, "override" | "supplier" | "cost" | "default">;
  conflicts: Array<{ field: string; erp_value: number; local_value: number; winner: string }>;
  supplier_version: number | null;
  override_version: number | null;
  flags: string[];
}

export interface OverrideView {
  sku: string;
  supplier_id: string;
  version: number;
  override: OverrideDoc | null;
  history: Array<{ version: number; valid_from: string; source: string; reason: string | null; changed_by: string; terms: OverrideDoc }>;
  effective: EffectiveTerms;
}

export interface UserRoles {
  user_id: string;
  roles: string[];
}

/** The message of a caught value, or the fallback when it is not an Error. */
/** An API refusal. ``code`` is the stable snake_case code services return; it is never shown to the user as it is. */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    public readonly currentVersion?: number,
    /** Columns the loader found missing in an export file (local load only). */
    public readonly missing?: string[],
    /** Customers that may be the same person (customer_probable_duplicate), masked by the gateway. */
    public readonly matches?: CustomerMatch[],
  ) {
    super(code);
    this.name = "ApiError";
  }
}

/** The Spanish message for an error. Unknown codes and technical errors fall back to the generic message, never to raw text. */
export function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    const key = `errors.${err.code}`;
    if (i18n.exists(key)) return i18n.t(key);
    // A refusal for lack of permission always gets the no-permission sentence, whatever code the server used.
    if (err.status === 403) return i18n.t("errors.auth_forbidden_role");
  }
  return fallback;
}

/** Per-product data-quality summary (feature 018); reasons are codes, never sentences. */
export interface QualitySummaryData {
  sku: string;
  period_start: string;
  period_end: string;
  days_in_period: number;
  days_with_data: number;
  coverage_ratio: string;
  gap_days: { from: string; to: string }[];
  rejected_count: number;
  quarantined_count: number;
  ambiguous_count: number;
  reason_counts: { key: string; count: number }[];
  excluded_by_type: { key: string; count: number }[];
  anomaly_count: number;
  censored_days: number;
  origin: "erp" | "local_export";
  config_version_id: string;
  built_at: string;
}

export interface AnomalyFlag {
  sku: string;
  day: string;
  rule_id: "mad_outlier" | "p95_cap" | "negative_qty";
  original_value: string;
  decision: "pending" | "accepted" | "excluded";
  decided_by: string | null;
  decided_at: string | null;
  reason_code: string | null;
}

/** Why a forecast is what it is (feature 018): versions, class, method and the reason for it, eligibility, provenance. SKU only. */
export interface ForecastExplanation {
  run_id: string;
  sku: string;
  model_version: string;
  dataset_version_id: string | null;
  config_version_id: string | null;
  history_start: string | null;
  history_end: string | null;
  abc: string | null;
  xyz: string | null;
  pattern: string | null;
  intermittent: boolean;
  method: string;
  method_reason_code: string;
  censored_days: number;
  anomaly_days_excluded: number;
  provenance_mix: { observed?: number; estimated?: number; manual?: number };
  low: string | null;
  expected: string | null;
  high: string | null;
  confidence: "alta" | "media" | "baja" | null;
  confidence_reason_codes: string[];
  eligibility: "eligible" | "manual_review_only" | "not_eligible";
  eligibility_reason_codes: string[];
}

/** How well one product's method would have forecast past periods against the simple baseline (feature 018). SKU only; ratios as decimal strings. */
export interface ProductBacktest {
  backtest_run_id: string;
  sku: string;
  periods: number;
  wape: string | null;
  bias: string | null;
  baseline_wape: string | null;
  baseline_bias: string | null;
  beats_baseline: boolean;
  model_version: string;
  dataset_version_id: string | null;
  config_version_id: string | null;
  created_at: string;
}

/** The catalogue-wide quality distribution (feature 018): every bucket total equals the active product count. SKU only. */
export interface PortfolioBucket {
  key: string;
  count: number;
  drilldown: string;
}

export interface PortfolioSummary {
  filters: { category: string | null; supplier: string | null; origin?: "erp" | "local_export" };
  active_products: number;
  by_class: PortfolioBucket[];
  by_eligibility: PortfolioBucket[];
  by_confidence: PortfolioBucket[];
  worst_quality: { sku: string; coverage_ratio: string; rejected_share: string | null; anomaly_share: string | null }[];
}

export interface PortfolioList {
  bucket: string;
  key: string;
  total: number;
  skus: string[];
}

export interface PortfolioFilters {
  category?: string;
  supplier_id?: string;
  origin?: "erp" | "local_export"; // defaults to ERP; the two origins are never summed
}

export interface BacktestJob {
  job_id: string;
  status: "completed";
  reused: boolean;
  products: number;
}

export interface RiskItem {
  sku: string;
  risk_type: "stockout" | "expiry" | "data_quality";
  explanation_key: string;
  params?: JsonRecord;
}


export interface DashCard<T> {
  ok: boolean;
  data?: T;
  error?: string;
}

export interface DashSummary {
  day: string;
  inventory_value?: string | null;
  hidden_by_role?: string[];
  valued_with_estimate: number;
  unvalued_lots: number;
  value_basis: string;
  expiring_value?: string | null;
  stockout_risk: number;
  expiry_risk: number;
  coverage_days_avg: string | null;
  variants_without_demand: number;
  coverage_basis: { forecast: number; actual_90d: number };
  variant_count: number;
  forecast_available: boolean;
}

export interface DashTrend {
  from: string;
  to: string;
  series: Array<{ day: string; actual: number; censored_rows: number; kind: string }>;
  estimated: Array<{ day: string; mean: string; upper: string; kind: string }>;
  estimated_basis?: { variants: number; seed_assisted: number; reason: "no_forecast" | "company_wide_only" | null; upper_level: string };
}

export type IndicatorKey = "stock_value" | "coverage_days" | "demand" | "forecast" | "stockout_risk" | "expiry_exposure" | "capital_tied_up" | "purchasing_budget" | "wape" | "bias";
export type IndicatorState = "ok" | "no_data" | "stale" | "error" | "hidden_by_role";

export interface IndicatorPart {
  key: string;
  label_key: string;
  value: string | null;
  period?: { from: string; to: string } | undefined;
}

export interface IndicatorFreshness {
  source: "inventory_snapshot" | "movements" | "forecast" | "accuracy" | "budget_spend";
  refreshed_at: string | null;
  refreshed_at_original?: string | null | undefined;
  origin: "erp_sync" | "local_load" | "forecast" | "proposal";
  state: "ok" | "no_data" | "stale" | "error";
  stale_after_hours?: number | undefined;
}

/** One dashboard indicator in the v2 contract shape (packages/contracts/dto/dashboard_indicators.v2.schema.json). */
export interface Indicator {
  key: IndicatorKey;
  value: string | null;
  unit: "EUR" | "days" | "units" | "count" | "percent";
  state: IndicatorState;
  basis: string;
  definition_key: string;
  freshness: IndicatorFreshness;
  incomplete_count?: number | undefined;
  filters_unsupported?: Array<"date" | "warehouse" | "supplier" | "category" | "family"> | undefined;
  parts?: IndicatorPart[] | undefined;
}

export interface DashOverview {
  indicators?: Indicator[];
  summary: DashCard<DashSummary>;
  trend: DashCard<DashTrend>;
  abc_xyz: DashCard<{ cells: Array<{ abc: string; xyz: string; variant_count: number; value?: string }> }>;
  risks: DashCard<RiskItem[]>;
  options: DashCard<{ warehouses: Array<{ id: number; name: string }>; categories: Array<{ id: string; kind: string }>; families?: Array<{ id: string }>; family_available: boolean }>;
  accuracy: DashCard<{ run_id: string | null; window_days: number; metrics: Record<string, Record<string, string>> }>;
  spend: DashCard<{ proposal_id: string | null; week: string | null; status: string | null; total: string; by_supplier: Array<{ supplier_id: string; supplier_name: string | null; total: string }>; budget: string | null; over_budget: boolean }>;
  suppliers: DashCard<Array<{ id: string; name: string }>>;
}

export interface ForecastBasis {
  run_id: string;
  sku?: string | null;
  eligible: boolean;
  policy: string;
  seed_used: boolean;
  horizons?: Array<{ days: number; mean: number; upper: number }>;
  upper_level?: string;
}

export type DrillKind = "inventory_value" | "coverage" | "stockout_risk" | "expiry_risk" | "abc_xyz" | "trend_day" | "demand" | "forecast" | "capital" | "expiry_band";

export interface DrillRequest {
  kind: DrillKind;
  abc?: string | undefined;
  xyz?: string | undefined;
  day?: string | undefined;
  warehouse_id?: number | undefined;
  category?: string | undefined;
  family?: string | undefined;
  supplier_id?: string | undefined;
  limit?: number | undefined;
  offset?: number | undefined;
  sort?: "sku" | "name" | "figure" | undefined;
  order?: "asc" | "desc" | undefined;
  band?: "expired" | "d0_30" | "d31_60" | undefined;
  date_from?: string | undefined;
  date_to?: string | undefined;
}

/** One chart as a table of rows (the frozen v2 `ChartSeries`). Money travels as decimal strings; a role without cost access receives no money column. */
export interface ChartSeries {
  key: "demand_forecast" | "abc_xyz" | "expiry_bands" | "coverage_buckets" | "capital_by_group" | "forecast_error" | "stock_value_history";
  title_key: string;
  summary_params?: Record<string, unknown> | undefined;
  columns: string[];
  rows: Array<Array<string | number | null>>;
  range_available?: { from?: string; to?: string } | undefined;
  state: "ok" | "no_data" | "error";
}

/** The view of the dashboard to put in a file (feature 014): the indicators, one chart, or the products behind a figure. Only roles that may see costs can export. */
export type DashboardExportView = { kind: "cards" } | { kind: "chart"; chart: ChartSeries["key"] } | { kind: "drilldown"; drill: DrillRequest };

/** How fresh each source is and what was left out of the figures (the `dashboard_freshness.v1` contract). Counts only. */
export interface DashboardFreshness {
  sources: Array<{
    source: "inventory_snapshot" | "movements" | "aggregates" | "forecast" | "accuracy" | "budget_spend";
    refreshed_at: string | null;
    refreshed_at_original: string | null;
    origin: "erp_sync" | "local_load" | "forecast" | "proposal";
    state: "ok" | "no_data" | "stale" | "error";
    stale_after_hours: number;
  }>;
  excluded_records: number;
  local_load_excluded: number;
  review_list_link: string;
}

/** One product on its own dashboard page (feature 014). Identified by SKU only; `cost` exists only when the role may see costs. */
export interface DashboardSku {
  sku: string;
  name: string | null;
  stock: { on_hand: number | null };
  coverage: { days: string; basis: string } | null;
  demand: { units: number; days: number };
  forecast: { daily_mean: string; days: number } | null;
  supplier: { id: string } | null;
  expiry_lots: Array<{ batch: string; quantity: number; expiry_date: string | null; band: "expired" | "d0_30" | "d31_60" | "later" | "none" }>;
  states: string[];
  cost?: { value: string | null; estimated: boolean; unit_cost: string | null };
  /** Feature 022: the ERP marks the variant as unlimited stock; stock and coverage are then null. */
  is_infinite_stock?: boolean;
}

export interface DrillResponse {
  kind: DrillKind;
  truncated: boolean;
  total: number;
  offset?: number;
  sum?: string | null;
  rows: Array<{ sku: string | null; name: string | null; figure: string | null }>;
}

export interface DashFilters {
  warehouse_id?: number | undefined;
  category?: string | undefined;
  family?: string | undefined;
  days?: number | undefined;
  supplier_id?: string | undefined;
  date_from?: string | undefined;
  date_to?: string | undefined;
}

export interface VariantDetail {
  variant: {
    sku: string;
    name: string;
    pack_size: number;
    uom: string;
    is_infinite_stock?: boolean;
    product: { status?: string };
  };
  stock?: {
    on_hand: number;
    available: number;
    reserved: number;
    as_of: string;
  };
  demand: Array<{ day: string; warehouse_id: number; qty: number; censored: boolean }>;
  flows: Array<{ day: string; warehouse_id: number; flow: string; qty: number }>;
  history: Array<{ day: string; on_hand: number; censored: boolean }>;
  risks?: Array<{ risk_type: string; explanation_key: string; params: Record<string, unknown> }>;
  segment?: {
    abc: string;
    xyz: string;
    pattern: string;
    forecast_eligible: boolean;
    reasons: string[];
    metrics: JsonRecord;
  };
  history_reconciled?: boolean;
}

export interface ProposalExplanation {
  policy: string;
  forecast_eligible: boolean;
  forecast_basis?: "imported_estimates" | "actual_demand";
  service_level: string;
  horizon_days: number;
  expected_demand: number;
  safety_stock: number;
  order_up_to: number;
  reorder_point: number;
  need: number;
  top_up: boolean;
  clinical_critical: boolean;
  position: { on_hand: number; expiring: number; usable: number; inbound: number; total: number };
  supplier: {
    chosen: string;
    reason: string;
    alternatives: Array<{ supplier_id: string; unit_cost: string; qty: number; line_total: string; lead_time_days: number; chosen: boolean }>;
    rejected: Array<{ supplier_id: string; reason: string }>;
  };
  cost: { unit: string; source: string; status: string };
  constraints: string[];
  /** Which saved policy supplied each rule and in which version (feature 011): older proposals hold only the source, or nothing. */
  policy_applied?: Record<string, { source: string; revision: number } | string>;
  /** Feature 022: units asked for by customer special orders, and the orders they come from (no customer data). */
  special_qty?: number;
  special_orders?: CoveredOrder[];
  terms?: {
    supplier_version: number | null;
    override_version: number | null;
    sources: Record<string, string>;
    conflicts: Array<{ field: string; erp_value: unknown; local_value: unknown; winner: string }>;
    preferred: boolean;
    supplier_discount: string;
    /** Date (ISO) the supplier's order is expected, from its order days, cutoff, lead time and delivery weekdays; older proposals omit it. */
    expected_delivery_date?: string;
    /** Present when the cost was quoted in another currency and converted with a stored ECB rate. */
    fx?: { currency: string; original_cost: string; eur_per_unit: string; published_on: string };
  };
}

export interface ProposalLine {
  id: string;
  sku: string | null;
  product_name: string | null;
  supplier_id: string;
  supplier_name: string | null;
  qty: number;
  unit_cost_with_recargo: string;
  line_total: string;
  risk: string;
  confidence: string;
  manual_override: boolean;
  topup: boolean;
  /** Feature 022: units of this line asked for by customer special orders; older proposals omit it. */
  special_order_qty?: number;
  constraints_applied: string[];
  explanation: ProposalExplanation;
}

export interface SupplierGroup {
  supplier_id: string;
  supplier_name: string | null;
  subtotal: string;
  discount: string;
  delivery_charge: string;
  total_cost: string;
  expected_delivery_date: string | null;
  minimum_status: string;
  free_delivery: boolean;
  /** When the buyer confirmed the order placed with this supplier; null or absent while it is not confirmed. */
  confirmed_at?: string | null;
}

export type ProposalStatus = "draft" | "submitted" | "approved" | "exported" | "confirmed" | "superseded";

export interface ProposalSummary {
  id: string;
  week: string;
  status: ProposalStatus;
  version: number;
  created_by: string;
  updated_at: string;
}

export interface Proposal extends Omit<ProposalSummary, "updated_at"> {
  last_edited_by: string | null;
  lines: ProposalLine[];
  supplier_groups: SupplierGroup[];
  terms_version_ids: Record<string, unknown> | null;
  policy_version_ids?: Record<string, unknown> | null;
  dataset_version_id?: string | null;
  forecast_run_id?: string | null;
  approval: { approver: string; decision: string; version: number; valid: boolean } | null;
  warnings?: string[];
  /** Feature 022 (FR-011): after a line edit, the special orders the line no longer covers, newest first. */
  uncovered_special_orders?: CoveredOrder[];
  /** Needed variants the plan could not source (FR-014): shown to the buyer, never dropped silently. */
  review_notes?: Array<{ code: string; sku: string | null; product_name: string | null }>;
  flags?: ProposalFlags | null;
}

/** What a binding budget did to the proposal (feature 011): the lines left out, the caps that bound, and the excess a person must decide on. */
export interface DeferredLine {
  sku: string | null;
  product_name: string | null;
  needed_qty: number | null;
  estimated_cost: string | null;
  reason: string | null;
  bound_by: Array<{ kind: string; supplier_name?: string | null }>;
}

export interface ProposalFlags {
  over_budget?: string;
  notes?: string[];
  deferred?: DeferredLine[];
}

/** Local export loader (MMI 004): present only in the local environment. */
export type LocalLoadKind = "suppliers" | "inventory" | "movements";

export interface LocalLoadReviewItem {
  row: number;
  code: string;
  detail?: string;
  source?: "loader" | "platform";
  kind?: LocalLoadKind;
}

export interface LocalLoadResult {
  run_id: string;
  kind: LocalLoadKind;
  rows: number;
  loaded: number;
  updated: number;
  unchanged: number;
  quarantined: number;
  excluded: number;
  services: number;
  differences?: number;
  review: LocalLoadReviewItem[];
  interpretations?: { tax_included_rows?: number; tax_excluded_rows?: number; timezone?: string };
}

export interface LocalLoadDifference {
  id: string;
  sku: string;
  field: string;
  app_value: string;
  file_value: string;
  status: "open" | "accepted" | "ignored";
}

let unauthorizedListener: (() => void) | null = null;

/** Registers a callback for HTTP 401 answers from any call except the session probe and sign-in (FR-020). */
export function onUnauthorized(listener: (() => void) | null): void {
  unauthorizedListener = listener;
}

let forbiddenListener: (() => void) | null = null;
/** Called when the server refuses an action for lack of a role, so the app can re-read the person's roles (feature 012). */
export function onForbidden(listener: (() => void) | null): void {
  forbiddenListener = listener;
}

export function auditParams(q: AuditQuery, cursor?: string): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v) p.set(k, k === "from" || k === "to" ? new Date(v).toISOString() : v);
  if (cursor) p.set("cursor", cursor);
  return p.toString();
}

export class ApiClient {
  private baseUrl = "/api";

  private async request<T>(path: string, options: RequestInit = {}): Promise<T> {
    const headers = new Headers(options.headers);
    headers.set("Accept", "application/json");

    if (["POST", "PUT", "DELETE", "PATCH"].includes(options.method?.toUpperCase() || "")) {
      if (csrfToken) {
        headers.set("X-CSRF-Token", csrfToken);
      }
      if (options.body && !(options.body instanceof FormData)) {
        headers.set("Content-Type", "application/json");
      }
    }

    const response = await fetch(`${this.baseUrl}${path}`, {
      ...options,
      headers,
      credentials: "same-origin",
    });

    if (response.status === 401 && path !== "/me" && !path.startsWith("/auth/")) unauthorizedListener?.();
    if (response.status === 403 && path !== "/me" && !path.startsWith("/auth/")) forbiddenListener?.();

    if (!response.ok) {
      const err = await response.json().catch(() => ({}) as { detail?: unknown });
      const detail = (err as { detail?: unknown }).detail;
      const code = typeof detail === "string" && /^[a-z][a-z0-9_:]*$/.test(detail) ? detail : Array.isArray(detail) ? "request_invalid" : "unknown";
      const current = (err as { current_version?: unknown }).current_version;
      const missing = (err as { missing?: unknown }).missing;
      throw new ApiError(response.status, code, typeof current === "number" ? current : undefined,
        Array.isArray(missing) ? missing.filter((m): m is string => typeof m === "string") : undefined,
        Array.isArray((err as { matches?: unknown }).matches) ? (err as { matches: CustomerMatch[] }).matches : undefined);
    }

    if (response.status === 204) {
      return {} as T;
    }

    return response.json();
  }

  async getMe(): Promise<UserSession> {
    const data = await this.request<UserSession>("/me");
    if (data.csrf_token) {
      setCsrfToken(data.csrf_token);
    }
    return data;
  }

  async getAuthConfig(): Promise<{ mode: "dev" | "entra" | "none" }> {
    return this.request("/auth/config");
  }

  async devLogin(userId: string, roles: string[]): Promise<UserSession> {
    const data = await this.request<UserSession>("/auth/dev-login", {
      method: "POST",
      body: JSON.stringify({ user_id: userId, roles }),
    });
    setCsrfToken(data.csrf_token);
    return data;
  }

  async logout(): Promise<void> {
    await this.request<void>("/auth/logout", { method: "POST" });
    setCsrfToken(null);
  }

  async getForecastBasis(sku: string): Promise<ForecastBasis> {
    return this.request(`/dashboard/skus/${encodeURIComponent(sku)}/forecast-basis`);
  }

  async getDrilldown(r: DrillRequest): Promise<DrillResponse> {
    const q = new URLSearchParams({ kind: r.kind });
    if (r.abc) q.set("abc", r.abc);
    if (r.xyz) q.set("xyz", r.xyz);
    if (r.day) q.set("day", r.day);
    if (r.warehouse_id !== undefined) q.set("warehouse_id", String(r.warehouse_id));
    if (r.category) q.set("category", r.category);
    if (r.family) q.set("family", r.family);
    if (r.supplier_id) q.set("supplier_id", r.supplier_id);
    if (r.limit !== undefined) q.set("limit", String(r.limit));
    if (r.offset) q.set("offset", String(r.offset));
    if (r.sort) q.set("sort", r.sort);
    if (r.sort && r.order) q.set("order", r.order);
    if (r.band) q.set("band", r.band);
    if (r.date_from) q.set("date_from", r.date_from);
    if (r.date_to) q.set("date_to", r.date_to);
    return this.request<DrillResponse>(`/dashboard/drilldown?${q.toString()}`);
  }

  async getDashboardCharts(f: DashFilters, keys: ChartSeries["key"][] = []): Promise<{ charts: ChartSeries[] }> {
    const q = new URLSearchParams();
    if (keys.length > 0) q.set("keys", keys.join(","));
    if (f.warehouse_id !== undefined) q.set("warehouse_id", String(f.warehouse_id));
    if (f.category) q.set("category", f.category);
    if (f.family) q.set("family", f.family);
    if (f.supplier_id) q.set("supplier_id", f.supplier_id);
    if (f.date_from) q.set("date_from", f.date_from);
    if (f.date_to) q.set("date_to", f.date_to);
    const qs = q.toString();
    return this.request<{ charts: ChartSeries[] }>(`/dashboard/charts${qs ? `?${qs}` : ""}`);
  }

  async exportDashboard(view: DashboardExportView, f: DashFilters, loadedAt?: string | null): Promise<{ blob: Blob; filename: string; rows: number }> {
    const q = new URLSearchParams({ kind: view.kind });
    if (loadedAt) q.set("loaded_at", loadedAt);                       // when the screen loaded its data: the file says so if newer data exists
    if (view.kind === "chart") q.set("chart", view.chart);
    if (view.kind === "drilldown") {
      const d = view.drill;
      q.set("drill_kind", d.kind);
      for (const [k, v] of [["abc", d.abc], ["xyz", d.xyz], ["day", d.day], ["band", d.band], ["sort", d.sort], ["order", d.sort ? d.order : undefined]] as const) if (v) q.set(k, v);
    }
    const scope = view.kind === "drilldown" ? { ...f, warehouse_id: view.drill.warehouse_id ?? f.warehouse_id, category: view.drill.category ?? f.category, family: view.drill.family ?? f.family, supplier_id: view.drill.supplier_id ?? f.supplier_id } : f;
    if (scope.warehouse_id !== undefined) q.set("warehouse_id", String(scope.warehouse_id));
    for (const [k, v] of [["category", scope.category], ["family", scope.family], ["supplier_id", scope.supplier_id], ["date_from", f.date_from], ["date_to", f.date_to]] as const) if (v) q.set(k, v);
    const res = await fetch(`${this.baseUrl}/dashboard/export?${q.toString()}`, { credentials: "same-origin", headers: { Accept: "text/csv" } });
    if (!res.ok) {
      const body = (await res.json().catch(() => ({}))) as { detail?: unknown };
      throw new ApiError(res.status, typeof body.detail === "string" && /^[a-z][a-z0-9_:]*$/.test(body.detail) ? body.detail : "unknown");
    }
    const named = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "");
    return { blob: await res.blob(), filename: named?.[1] ?? "panel.csv", rows: Number(res.headers.get("X-Export-Rows") ?? 0) };
  }

  async getDashboardFreshness(): Promise<DashboardFreshness> {
    return this.request<DashboardFreshness>("/dashboard/freshness");
  }

  async getDashboardSku(sku: string): Promise<DashboardSku> {
    return this.request<DashboardSku>(`/dashboard/skus/${encodeURIComponent(sku)}`);
  }

  async getDashboardOverview(f: DashFilters = {}): Promise<DashOverview> {
    const q = new URLSearchParams();
    if (f.warehouse_id !== undefined) q.set("warehouse_id", String(f.warehouse_id));
    if (f.category) q.set("category", f.category);
    if (f.family) q.set("family", f.family);
    if (f.days) q.set("days", String(f.days));
    if (f.supplier_id) q.set("supplier_id", f.supplier_id);
    if (f.date_from) q.set("date_from", f.date_from);
    if (f.date_to) q.set("date_to", f.date_to);
    const qs = q.toString();
    return this.request<DashOverview>(`/dashboard/overview${qs ? `?${qs}` : ""}`);
  }

  async getRisks(warehouseId?: number): Promise<RiskItem[]> {
    const query = warehouseId !== undefined ? `?warehouse_id=${warehouseId}` : "";
    return this.request<RiskItem[]>(`/dashboard/risk${query}`);
  }

  async getVariant(sku: string): Promise<VariantDetail> {
    return this.request<VariantDetail>(`/inventory/skus/${encodeURIComponent(sku)}`);
  }

  async getImportErrors(): Promise<{ count: number; items: ImportErrorItem[] }> {
    return this.request<{ count: number; items: ImportErrorItem[] }>("/data-quality/import-errors");
  }

  async getSyncIssues(limit = 50, offset = 0): Promise<{ total: number; items: SyncIssueItem[] }> {
    return this.request<{ total: number; items: SyncIssueItem[] }>(`/data-quality/sync-issues?limit=${limit}&offset=${offset}`);
  }

  async resolveImportError(id: number, decision: "release" | "ignore"): Promise<void> {
    await this.request<void>(`/data-quality/import-errors/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    });
  }

  async getPortfolio(filters: PortfolioFilters = {}): Promise<PortfolioSummary> {
    const q = new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString();
    return this.request<PortfolioSummary>(`/quality/portfolio${q ? `?${q}` : ""}`);
  }

  async getPortfolioProducts(bucket: string, key: string, filters: PortfolioFilters = {}, offset = 0, limit = 50): Promise<PortfolioList> {
    const q = new URLSearchParams({ bucket, key, limit: String(limit), offset: String(offset), ...Object.fromEntries(Object.entries(filters).filter(([, v]) => v)) }).toString();
    return this.request<PortfolioList>(`/quality/portfolio/products?${q}`);
  }

  async startBacktest(scope: "catalogue" | "product", sku?: string): Promise<BacktestJob> {
    return this.request<BacktestJob>("/forecast/backtests", { method: "POST", body: JSON.stringify({ scope, sku: sku ?? null }) });
  }

  async getProductBacktest(sku: string): Promise<ProductBacktest> {
    return this.request<ProductBacktest>(`/forecast/products/${encodeURIComponent(sku)}/backtest`);
  }

  async getForecastExplanation(sku: string, runId?: string): Promise<ForecastExplanation> {
    const query = runId ? `?run_id=${encodeURIComponent(runId)}` : "";
    return this.request<ForecastExplanation>(`/forecast/products/${encodeURIComponent(sku)}/explanation${query}`);
  }

  async getQualitySummary(sku: string): Promise<QualitySummaryData> {
    return this.request<QualitySummaryData>(`/quality/products/${encodeURIComponent(sku)}`);
  }

  async getQualityAnomalies(sku: string): Promise<AnomalyFlag[]> {
    const res = await this.request<{ anomalies: AnomalyFlag[] }>(`/quality/products/${encodeURIComponent(sku)}/anomalies`);
    return res.anomalies;
  }

  async decideAnomaly(sku: string, day: string, decision: "accepted" | "excluded", reasonCode?: string): Promise<void> {
    await this.request<unknown>(`/quality/products/${encodeURIComponent(sku)}/anomalies/${day}`, {
      method: "PUT",
      body: JSON.stringify({ decision, reason_code: reasonCode ?? null }),
    });
  }

  async getSuppliers(): Promise<SupplierSummary[]> {
    return this.request<SupplierSummary[]>("/suppliers");
  }

  async getCosts(): Promise<CostRecord[]> {
    return this.request<CostRecord[]>("/costs");
  }

  async getCostWrites(): Promise<CostWriteRecord[]> {
    return this.request<CostWriteRecord[]>("/cost-writes");
  }

  async approveCostWrite(writeId: string): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/cost-writes/${writeId}/approve`, { method: "POST" });
  }

  /** The buyer's opening cost for a pair whose ERP record has none. It becomes a lot entry, never a free supplier cost. */
  async addOpeningCost(body: { sku: string; supplier_id: string; amount: string; includes_recargo: boolean }): Promise<JsonRecord> {
    return this.request<JsonRecord>("/lot-costs", { method: "POST", body: JSON.stringify({ ...body, lot: "opening", source: "buyer_entry", quantity: 0 }) });
  }

  /** Builds the review request carrying the median of the lots in stock (or the opening entry). Nothing is sent to the ERP from here. */
  async requestCostUpdate(sku: string, supplierId: string): Promise<{ status: string; warnings: string[]; request_id: string | null }> {
    return this.request<{ status: string; warnings: string[]; request_id: string | null }>("/cost-updates", {
      method: "POST", body: JSON.stringify({ sku, supplier_id: supplierId }),
    });
  }

  /** Admin only: replaces the median with their own value. It still has to be released by a different buyer. */
  async overrideCostWrite(writeId: string, value: string, reason: string): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/cost-writes/${writeId}/override`, { method: "POST", body: JSON.stringify({ value, reason }) });
  }

  /** Correction of what a lot cost, on arrival of the goods. There is no way to type a free supplier cost. */
  async correctLotCost(body: LotCostCorrection): Promise<JsonRecord> {
    return this.request<JsonRecord>("/lot-costs", { method: "POST", body: JSON.stringify(body) });
  }

  async getProposals(): Promise<ProposalSummary[]> {
    return this.request<ProposalSummary[]>("/proposals");
  }

  async getProposal(id: string): Promise<Proposal> {
    return this.request<Proposal>(`/proposals/${id}`);
  }

  /** Every change carries the version the user was looking at, so a stale view is refused instead of overwritten. */
  async editProposalLine(proposalId: string, lineId: string, qty: number, version: number): Promise<Proposal> {
    return this.request<Proposal>(`/proposals/${proposalId}/lines/${lineId}`, {
      method: "PUT",
      body: JSON.stringify({ qty }),
      headers: { "If-Match": `"${version}"` },
    });
  }

  async submitProposal(proposalId: string, version: number): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/proposals/${proposalId}/submit`, { method: "POST", headers: { "If-Match": `"${version}"` } });
  }

  async approveProposal(proposalId: string, version: number): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/proposals/${proposalId}/approve`, { method: "POST", headers: { "If-Match": `"${version}"` } });
  }

  /** The order a buyer already placed with one supplier, with the real quantities and costs. */
  async confirmSupplierOrder(proposalId: string, supplierId: string, lines: Array<{ line_id: string; qty: number; cost_with_recargo: string }>): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/proposals/${encodeURIComponent(proposalId)}/orders/${encodeURIComponent(supplierId)}/confirm`, { method: "POST", body: JSON.stringify({ lines }) });
  }

  async getPolicyConsole(): Promise<PolicyConsole> {
    return this.request<PolicyConsole>("/policy-console");
  }

  async getPolicy(scope: string, key: string): Promise<PolicyDetail> {
    return this.request<PolicyDetail>(`/policies/${scope}/${encodeURIComponent(key)}`);
  }

  async putPolicy(scope: string, key: string, body: Record<string, unknown>, version: number): Promise<{ revision: number }> {
    return this.request<{ revision: number }>(`/policies/${scope}/${encodeURIComponent(key)}`, {
      method: "PUT",
      headers: version > 0 ? { "If-Match": `"${version}"` } : {},
      body: JSON.stringify(body),
    });
  }

  /** Removes an override: a new revision with every field empty, so the inherited or default value applies again. */
  async clearPolicy(scope: string, key: string, version: number): Promise<{ revision: number }> {
    return this.request<{ revision: number }>(`/policies/${scope}/${encodeURIComponent(key)}`, { method: "DELETE", headers: { "If-Match": `"${version}"` } });
  }

  async previewPolicy(scope: string, key: string, body: Record<string, unknown>): Promise<PolicyPreview> {
    return this.request<PolicyPreview>(`/policies/${scope}/${encodeURIComponent(key)}/preview`, { method: "POST", body: JSON.stringify(body) });
  }

  async putBudgetCap(body: Record<string, unknown>, version: number): Promise<{ weekly_budget: string | null; revision: number }> {
    return this.request<{ weekly_budget: string | null; revision: number }>("/budget-caps", {
      method: "PUT",
      headers: version > 0 ? { "If-Match": `"${version}"` } : {},
      body: JSON.stringify(body),
    });
  }

  async getEffectivePolicy(sku: string): Promise<EffectivePolicy> {
    return this.request<EffectivePolicy>(`/products/${encodeURIComponent(sku)}/effective-policy`);
  }

  async getPolicyAudit(q: PolicyAuditQuery = {}): Promise<PolicyAuditPage> {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries({ scope: q.scope, outcome: q.outcome, from: q.from, to: q.to, page: q.page && q.page > 1 ? String(q.page) : undefined })) {
      if (value) params.set(key, value);
    }
    const qs = params.toString();
    return this.request<PolicyAuditPage>(`/policy-audit${qs ? `?${qs}` : ""}`);
  }

  async getStocking(sku: string): Promise<StockingSetting> {
    return this.request<StockingSetting>(`/stocking/${encodeURIComponent(sku)}`);
  }

  async putStocking(sku: string, body: { stocking_mode: string; min_floor_units: number }, version: number): Promise<{ revision: number }> {
    return this.request<{ revision: number }>(`/stocking/${encodeURIComponent(sku)}`, {
      method: "PUT",
      headers: version > 0 ? { "If-Match": `"${version}"` } : {},
      body: JSON.stringify(body),
    });
  }

  async getOverrides(status: string = "pending"): Promise<OverrideRequest[]> {
    return this.request<OverrideRequest[]>(`/policy-overrides?status=${status}`);
  }

  async getRecommendation(sku: string): Promise<Recommendation> {
    return this.request<Recommendation>(`/policy-overrides/recommendation/${encodeURIComponent(sku)}`);
  }

  async createOverride(body: { sku: string; field: string; requested_value: number; reason: string }): Promise<OverrideRequest> {
    return this.request<OverrideRequest>("/policy-overrides", { method: "POST", body: JSON.stringify(body) });
  }

  async decideOverride(id: string, action: "approve" | "reject" | "revert"): Promise<OverrideRequest> {
    return this.request<OverrideRequest>(`/policy-overrides/${id}/${action}`, { method: "POST", body: JSON.stringify({}) });
  }

  async getCriticality(): Promise<{ products: CriticalProduct[] }> {
    return this.request<{ products: CriticalProduct[] }>("/criticality");
  }

  async setCriticality(sku: string, critical: boolean): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/products/${encodeURIComponent(sku)}/criticality`, { method: "PUT", body: JSON.stringify({ critical }) });
  }

  async addExclusion(body: { sku: string | null; from_day: string; to_day: string; reason_code: string; detail?: string }): Promise<{ id: number }> {
    return this.request<{ id: number }>("/demand-rules/exclusions", { method: "POST", body: JSON.stringify(body) });
  }

  async toggleExclusion(id: number, active: boolean, version: number): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/demand-rules/exclusions/${id}`, { method: "PUT", headers: { "If-Match": `"${version}"` }, body: JSON.stringify({ active }) });
  }

  /** The global rule when `target` is omitted; otherwise the rule for a segment or, by SKU, a product. */
  async putCensoringRule(rule: string, value: number, version: number, target?: { scope: "segment" | "product"; key: string }): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/demand-rules/rules/${rule}`, {
      method: "PUT",
      headers: version > 0 ? { "If-Match": `"${version}"` } : {},
      body: JSON.stringify(target ? { value, scope: target.scope, key: target.key } : { value }),
    });
  }

  /** The category history of a product addressed by SKU (the dashboard detail and the safety-stock screen). */
  async getSegmentHistoryBySku(sku: string): Promise<{ sku: string; history: SegmentHistoryRow[] }> {
    return this.request<{ sku: string; history: SegmentHistoryRow[] }>(`/products/${encodeURIComponent(sku)}/segment-history`);
  }

  async putParameter(key: string, value: string, version: number): Promise<{ revision: number }> {
    return this.request<{ revision: number }>(`/parameters/${encodeURIComponent(key)}`, {
      method: "PUT",
      headers: version > 0 ? { "If-Match": `"${version}"` } : {},
      body: JSON.stringify({ value }),
    });
  }

  async requestForecast(): Promise<{ run_id: string; reused: boolean }> {
    return this.request<{ run_id: string; reused: boolean }>("/forecast/runs", { method: "POST", body: JSON.stringify({}) });
  }


  async getSeedDatasets(): Promise<{ datasets: SeedDataset[] }> {
    return this.request<{ datasets: SeedDataset[] }>("/imports");
  }

  async getSuppliersFiltered(filter: { status?: string; classification?: string; q?: string }): Promise<SupplierSummary[]> {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(filter)) if (v) params.set(k, v);
    const qs = params.toString();
    return this.request<SupplierSummary[]>(`/suppliers${qs ? `?${qs}` : ""}`);
  }

  async createSupplier(body: SupplierInputDoc, confirmDuplicate = false): Promise<SupplierSummary> {
    return this.request<SupplierSummary>(`/suppliers${confirmDuplicate ? "?confirm_duplicate=true" : ""}`, { method: "POST", body: JSON.stringify(body) });
  }

  async updateSupplier(id: string, changes: Partial<SupplierInputDoc>, version: number, confirmDuplicate = false): Promise<SupplierSummary> {
    return this.request<SupplierSummary>(`/suppliers/${encodeURIComponent(id)}${confirmDuplicate ? "?confirm_duplicate=true" : ""}`, {
      method: "PATCH",
      headers: { "If-Match": `"${version}"` },
      body: JSON.stringify(changes),
    });
  }

  async deactivateSupplier(id: string, confirm: boolean): Promise<DeactivationPreview> {
    return this.request<DeactivationPreview>(`/suppliers/${encodeURIComponent(id)}/deactivate`, { method: "POST", body: JSON.stringify({ confirm }) });
  }

  async reactivateSupplier(id: string): Promise<SupplierSummary> {
    return this.request<SupplierSummary>(`/suppliers/${encodeURIComponent(id)}/reactivate`, { method: "POST" });
  }

  async getSupplierLinks(id: string): Promise<SupplierLinkRow[]> {
    return this.request<SupplierLinkRow[]>(`/suppliers/${encodeURIComponent(id)}/links`);
  }

  async putSupplierLink(id: string, sku: string, body: LinkInputDoc): Promise<{ cost: string; erp_link: string; write_case: string | null; warnings: string[] }> {
    return this.request(`/suppliers/${encodeURIComponent(id)}/links/${encodeURIComponent(sku)}`, { method: "PUT", body: JSON.stringify(body) });
  }

  async deleteSupplierLink(id: string, sku: string): Promise<void> {
    await this.request<unknown>(`/suppliers/${encodeURIComponent(id)}/links/${encodeURIComponent(sku)}`, { method: "DELETE" });
  }

  async previewBulkLinks(id: string, criteria: { skus?: string[]; q?: string }): Promise<BulkPreview> {
    return this.request<BulkPreview>(`/suppliers/${encodeURIComponent(id)}/links/bulk/preview`, { method: "POST", body: JSON.stringify(criteria) });
  }

  async applyBulkLinks(id: string, batchId: string, skipConflicts: boolean): Promise<BulkApplyResult> {
    return this.request(`/suppliers/${encodeURIComponent(id)}/links/bulk/apply`, { method: "POST", body: JSON.stringify({ batch_id: batchId, skip_conflicts: skipConflicts }) });
  }

  async parseAssignmentFile(file: File): Promise<BulkFileResult> {
    const form = new FormData();
    form.append("file", file);
    return this.request<BulkFileResult>("/links/bulk/file", { method: "POST", body: form });
  }

  async getSupplierReviewItems(): Promise<SupplierReviewItem[]> {
    return this.request<SupplierReviewItem[]>("/suppliers/review-items");
  }

  async resolveSupplierReviewItem(id: string, decision: "merge_into" | "keep_both" | "ignore", mergeInto?: string): Promise<void> {
    await this.request<unknown>(`/suppliers/review-items/${encodeURIComponent(id)}/resolve`, {
      method: "POST",
      body: JSON.stringify(mergeInto ? { decision, merge_into: mergeInto } : { decision }),
    });
  }

  async getLocalLoadCapability(): Promise<{ enabled: boolean }> {
    return this.request<{ enabled: boolean }>("/local-load/capability");
  }

  async checkLocalLoad(kind: LocalLoadKind, file: File): Promise<LocalLoadResult> {
    const form = new FormData();
    form.append("file", file);
    return this.request<LocalLoadResult>(`/local-load/${kind}/check`, { method: "POST", body: form });
  }

  async runLocalLoad(kind: LocalLoadKind, file: File, acknowledgeInterpretation: boolean, idempotencyKey: string): Promise<LocalLoadResult> {
    const form = new FormData();
    form.append("file", file);
    return this.request<LocalLoadResult>(`/local-load/${kind}?acknowledge_interpretation=${acknowledgeInterpretation ? "true" : "false"}`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: form,
    });
  }

  async getLocalLoadRuns(): Promise<LocalLoadResult[]> {
    return this.request<LocalLoadResult[]>("/local-load/runs");
  }

  async getLocalLoadReview(): Promise<LocalLoadReviewItem[]> {
    return this.request<LocalLoadReviewItem[]>("/local-load/review");
  }

  async getLocalLoadDifferences(): Promise<LocalLoadDifference[]> {
    return this.request<LocalLoadDifference[]>("/local-load/differences");
  }

  async decideLocalLoadDifference(id: string, decision: "accept" | "ignore"): Promise<void> {
    await this.request<unknown>(`/local-load/differences/${encodeURIComponent(id)}/${decision}`, { method: "POST" });
  }

  async getMappings(): Promise<MappingInfo> {
    return this.request<MappingInfo>("/imports/mappings");
  }

  async saveMapping(name: string, columnMap: Record<string, string>): Promise<{ id: string }> {
    return this.request<{ id: string }>("/imports/mappings", { method: "POST", body: JSON.stringify({ name, column_map: columnMap }) });
  }

  async uploadSeed(file: File, name: string): Promise<SeedUpload> {
    const form = new FormData();
    form.append("file", file);
    form.append("name", name);
    return this.request<SeedUpload>("/imports", { method: "POST", body: form });
  }

  /** Returns the result, or ``queued`` when a large file was sent to the background (the status section then shows it). */
  async validateSeed(id: string, columnMap: Record<string, string>): Promise<SeedValidation | SeedQueued> {
    return this.request<SeedValidation | SeedQueued>(`/imports/${id}/validate`, { method: "POST", body: JSON.stringify({ column_map: columnMap }) });
  }

  async getSeedJobs(): Promise<{ jobs: SeedJob[]; background_over_rows: number }> {
    return this.request<{ jobs: SeedJob[]; background_over_rows: number }>("/imports/jobs");
  }

  async getSeedQuarantine(id: string): Promise<{ rows: SeedQuarantineRow[] }> {
    return this.request<{ rows: SeedQuarantineRow[] }>(`/imports/${id}/quarantine`);
  }

  async dryRunSeed(id: string): Promise<SeedDryRun> {
    return this.request<SeedDryRun>(`/imports/${id}/dry-run`, { method: "POST", body: JSON.stringify({}) });
  }

  async activateSeed(id: string, acknowledgeDuplicate: boolean, reason?: SeedReason): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/imports/${id}/activate`, {
      method: "POST",
      body: JSON.stringify({ acknowledge_duplicate: acknowledgeDuplicate, ...(reason ? { reason_code: reason.code, ...(reason.detail ? { reason_detail: reason.detail } : {}) } : {}) }),
    });
  }

  async rollbackSeed(reason: SeedReason): Promise<JsonRecord> {
    return this.request<JsonRecord>("/imports/rollback", { method: "POST", body: JSON.stringify({ reason_code: reason.code, ...(reason.detail ? { reason_detail: reason.detail } : {}) }) });
  }

  async rejectSeed(id: string): Promise<void> {
    await this.request<void>(`/imports/${id}/reject`, { method: "POST", body: JSON.stringify({}) });
  }


  async searchOrderProducts(q: string): Promise<{ products: Array<{ sku: string; name: string | null }> }> {
    return this.request(`/special-orders/products?${new URLSearchParams({ q })}`);
  }

  async getOrderProductStock(sku: string): Promise<{ sku: string; stock: StockFigure | null }> {
    return this.request(`/special-orders/products/stock?${new URLSearchParams({ sku })}`);
  }

  async getSpecialOrders(filters: { state?: string; q?: string; page?: number } = {}): Promise<{ orders: SpecialOrderSummary[]; total: number; page: number }> {
    const q = new URLSearchParams(Object.entries(filters).filter(([, v]) => v).map(([k, v]) => [k, String(v)])).toString();
    return this.request(`/special-orders${q ? `?${q}` : ""}`);
  }

  async getSpecialOrder(id: string): Promise<SpecialOrder> {
    return this.request<SpecialOrder>(`/special-orders/${encodeURIComponent(id)}`);
  }

  async specialOrderAction(id: string, action: "cancel" | { line: string; step: "received" | "handed-over" | "link" }, body: Record<string, unknown> = {}): Promise<SpecialOrder> {
    const path = action === "cancel" ? "cancel" : `lines/${encodeURIComponent(action.line)}/${action.step}`;
    return this.request<SpecialOrder>(`/special-orders/${encodeURIComponent(id)}/${path}`, { method: "POST", body: JSON.stringify(body) });
  }

  async getOrderAttention(): Promise<{ lines: AttentionLine[] }> {
    return this.request("/special-orders/attention");
  }

  async searchCustomers(q: string): Promise<{ matches: CustomerMatch[] }> {
    return this.request(`/customers/search?${new URLSearchParams({ q })}`);
  }

  async getCustomersStatus(): Promise<{ enabled: boolean }> {
    return this.request("/customers/status");
  }

  /** Read from Siweb for this moment only: never keep the answer. */
  async getCustomerContact(ref: number): Promise<{ customer_ref: number; name: string; phone: string | null; email: string | null }> {
    return this.request(`/customers/${ref}`);
  }

  async getBlockedCustomer(orderId: string, reason: "legal_claim" | "authority_request"): Promise<{ customer_ref: number | null; customer_name: string | null }> {
    return this.request(`/admin/special-orders/${encodeURIComponent(orderId)}/customer`, { method: "POST", body: JSON.stringify({ reason }) });
  }

  async createCustomer(body: { name: string; phone?: string; email?: string; confirm_no_duplicate?: boolean }): Promise<{ customer_ref: number; name: string }> {
    return this.request("/customers", { method: "POST", body: JSON.stringify(body) });
  }

  async editSpecialOrder(id: string, body: { version: number; customer_ref?: number; quantities?: Record<string, number>; date_needed?: string | null }): Promise<SpecialOrder> {
    return this.request<SpecialOrder>(`/special-orders/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) });
  }

  async eraseCustomer(ref: number): Promise<{ blocked_orders: number }> {
    return this.request(`/admin/customers/${ref}/erasure`, { method: "POST", body: "{}" });
  }

  async createSpecialOrder(body: SpecialOrderRequest, idempotencyKey: string): Promise<SpecialOrder> {
    return this.request<SpecialOrder>("/special-orders", { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": idempotencyKey } });
  }

  async createScenario(body: ScenarioRequest, idempotencyKey: string): Promise<ScenarioDetail> {
    return this.request<ScenarioDetail>("/scenarios", { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": idempotencyKey } });
  }

  async getScenarios(): Promise<{ scenarios: ScenarioListItem[] }> {
    return this.request<{ scenarios: ScenarioListItem[] }>("/scenarios");
  }

  async getScenario(id: string): Promise<ScenarioDetail> {
    return this.request<ScenarioDetail>(`/scenarios/${id}`);
  }

  async promoteScenario(id: string): Promise<{ proposal_id: string; week: string; superseded: string[] }> {
    return this.request<{ proposal_id: string; week: string; superseded: string[] }>(`/scenarios/${id}/promote`, { method: "POST", body: JSON.stringify({}) });
  }

  async getServiceLevels(): Promise<{ history?: ServiceLevelEntry[] }> {
    return this.request<{ history?: ServiceLevelEntry[] }>("/config/service-levels");
  }


  async getDataStatus(): Promise<DataStatus> {
    return this.request<DataStatus>("/data-status");
  }

  async getAdminStatus(): Promise<AdminStatus> {
    return this.request<AdminStatus>("/admin/status");
  }

  async rerunForecast(): Promise<{ run_id: string; reused: boolean }> {
    return this.request<{ run_id: string; reused: boolean }>("/admin/rerun/forecast", { method: "POST", body: JSON.stringify({}) });
  }

  async rerunImportJob(jobId: string): Promise<{ job_id: string; reused: boolean }> {
    return this.request<{ job_id: string; reused: boolean }>(`/admin/rerun/import/${encodeURIComponent(jobId)}`, { method: "POST", body: JSON.stringify({}) });
  }

  async getRoles(): Promise<RolesListing> {
    return this.request<RolesListing>("/admin/roles");
  }

  async getRoleMirror(): Promise<RoleMirrorStatus> {
    return this.request<RoleMirrorStatus>("/admin/roles/mirror");
  }

  async retryRoleMirror(): Promise<{ requeued: number }> {
    return this.request<{ requeued: number }>("/admin/roles/mirror/retry", { method: "POST" });
  }

  async updateRoles(userId: string, roles: string[], active = true, expectedRevision?: number): Promise<JsonRecord> {
    return this.request<JsonRecord>(`/admin/roles/${encodeURIComponent(userId)}`, {
      method: "PUT",
      body: JSON.stringify(expectedRevision === undefined ? { roles, active } : { roles, active, expected_revision: expectedRevision }),
    });
  }

  async getOpsSummary(): Promise<OpsSummary> {
    return this.request<OpsSummary>("/admin/ops/summary");
  }

  async getQueue(): Promise<{ items: QueueItem[] }> {
    return this.request<{ items: QueueItem[] }>("/admin/ops/queue");
  }

  async retryQueueItem(kind: Exclude<QueueKind, "message">, id: string): Promise<unknown> {
    return this.request<unknown>(`/admin/ops/queue/${kind}/${encodeURIComponent(id)}/retry`, { method: "POST", body: JSON.stringify({}) });
  }

  async getAlerts(): Promise<AlertsListing> {
    return this.request<AlertsListing>("/admin/alerts");
  }

  async acknowledgeAlert(id: number): Promise<AlertRow> {
    return this.request<AlertRow>(`/admin/alerts/${id}/acknowledge`, { method: "POST", body: JSON.stringify({}) });
  }

  async getOpsSettings(): Promise<OpsThresholds> {
    return this.request<OpsThresholds>("/admin/ops/settings");
  }

  async saveOpsSettings(values: Partial<OpsThresholds>): Promise<OpsThresholds> {
    return this.request<OpsThresholds>("/admin/ops/settings", { method: "PUT", body: JSON.stringify(values) });
  }

  async getAudit(q: AuditQuery, cursor?: string): Promise<AuditPage> {
    return this.request<AuditPage>(`/admin/audit?${auditParams(q, cursor)}`);
  }

  async verifyAudit(): Promise<AuditVerify> {
    return this.request<AuditVerify>("/admin/audit/verify");
  }

  async exportAudit(q: AuditQuery): Promise<{ blob: Blob; truncated: boolean }> {
    const res = await fetch(`${this.baseUrl}/admin/audit/export?${auditParams(q)}`, { credentials: "same-origin", headers: { Accept: "text/csv" } });
    if (!res.ok) {
      const body = (await res.json().catch(() => ({}))) as { detail?: unknown };
      throw new ApiError(res.status, typeof body.detail === "string" && /^[a-z][a-z0-9_:]*$/.test(body.detail) ? body.detail : "unknown");
    }
    return { blob: await res.blob(), truncated: res.headers.get("X-Export-Truncated") === "true" };
  }

  async getSupplierTerms(supplierId: string): Promise<SupplierTermsView> {
    return this.request<SupplierTermsView>(`/suppliers/${encodeURIComponent(supplierId)}/terms`);
  }

  /** The optional key makes a retry of this very save safe: the server returns the first result instead of a conflict or a second version. */
  async putSupplierTerms(supplierId: string, payload: Record<string, unknown>, version: number, idempotencyKey?: string): Promise<{ version: number }> {
    return this.request<{ version: number }>(`/suppliers/${encodeURIComponent(supplierId)}/terms`, {
      method: "PUT",
      headers: saveHeaders(version, idempotencyKey),
      body: JSON.stringify(payload),
    });
  }

  /** Product-supplier terms are addressed by SKU; the ERP variant id never reaches the browser. */
  async getOverrideTerms(sku: string, supplierId: string): Promise<OverrideView> {
    return this.request<OverrideView>(`/product-suppliers/${encodeURIComponent(sku)}/${encodeURIComponent(supplierId)}/terms`);
  }

  async putOverrideTerms(sku: string, supplierId: string, payload: Record<string, unknown>, version: number, idempotencyKey?: string): Promise<{ version: number }> {
    return this.request<{ version: number }>(`/product-suppliers/${encodeURIComponent(sku)}/${encodeURIComponent(supplierId)}/terms`, {
      method: "PUT",
      headers: saveHeaders(version, idempotencyKey),
      body: JSON.stringify(payload),
    });
  }
}

function saveHeaders(version: number, idempotencyKey?: string): Record<string, string> {
  return { ...(version > 0 ? { "If-Match": `"${version}"` } : {}), ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}) };
}

export const api = new ApiClient();

/** Feature 022: a customer special order as the gateway returns it (special_order.v1); SKUs only, never Siweb ids. */
export type SpecialOrderLineState = "pending_link" | "pending" | "in_proposal" | "ordered" | "received" | "handed_over" | "cancelled";
export interface StockFigure {
  available: number;
  as_of: string | null;
}
export interface SpecialOrderLine {
  id: string;
  sku: string | null;
  product_name?: string | null;
  description: string | null;
  qty: number;
  state: SpecialOrderLineState;
  ordered_qty: number;
  received_qty: number;
  handed_over_qty: number;
  flags: string[];
  stock?: StockFigure | null;
}
export interface SpecialOrder {
  id: string;
  version: number;
  registered_by: string;
  registered_at: string;
  date_needed: string | null;
  customer_ref: number | null;
  customer_name: string | null;
  customer_state: string;
  closed_at?: string | null;
  lines: SpecialOrderLine[];
}
/** Feature 022: units of a proposal line that belong to one customer order. */
export interface CoveredOrder {
  order_id: string;
  qty: number;
  registered_at?: string;
}
/** Feature 022 (FR-010): an open special-order line the buyer must act on. */
export interface AttentionLine {
  order_id: string;
  line_id: string;
  sku: string | null;
  product_name?: string | null;
  qty: number;
  reason: "pending_link" | "no_supplier_or_cost" | "product_inactive" | "uncovered" | "not_confirmed" | "no_customer";
}
/** customer_match.v1: a Siweb customer found by name, phone or e-mail; phone and e-mail are masked. */
export interface CustomerMatch {
  customer_ref: number;
  name: string;
  phone_masked: string | null;
  email_masked: string | null;
}
export interface SpecialOrderSummary {
  id: string;
  version: number;
  registered_at: string;
  date_needed: string | null;
  customer_name: string | null;
  customer_state: string;
  closed_at: string | null;
  overdue: boolean;
  waiting_for_collection: boolean;
  days_waiting: number | null;
  lines: Array<{ id: string; sku: string | null; product_name: string | null; description: string | null; qty: number; state: SpecialOrderLineState }>;
}
export interface SpecialOrderRequest {
  lines: Array<{ sku?: string; description?: string; qty: number }>;
  date_needed?: string;
}
