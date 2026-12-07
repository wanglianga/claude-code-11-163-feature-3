// 与后端 schemas 对应的类型定义

export type Role = 'pm' | 'translator' | 'reviewer'
export type TranslationStatus = 'empty' | 'draft' | 'submitted' | 'approved'

export interface LoginUser {
  username: string
  display_name: string
  role: string
  roles: Role[]
}

export interface MessageKeyDto {
  id: number
  key: string
  page_code: string
  page_name: string
  context_tag: string
  description: string
  sample_data: Record<string, unknown>
  source_template: unknown
  current_revision: number
  is_deleted: boolean
}

export interface TranslationDto {
  id: number
  key_id: number
  key: string
  page_code: string
  context_tag: string
  language: string
  target_template: unknown | null
  status: TranslationStatus
  source_revision: number
  current_revision: number
  stale: boolean
  suggested: boolean
  last_translator: string | null
  last_reviewer: string | null
  source_template: unknown
  sample_data: Record<string, unknown>
}

export interface PrefillResult {
  strategy: 'cross_context' | 'context_bound'
  suggested: number
  skipped_already_filled: number
  suggestions: Array<{
    target_key: string
    donor_key: string
    context_tag: string
    target_template: unknown
  }>
}

export interface ReleaseItem {
  key: string
  page_code: string
  context_tag: string
  source_revision: number
  source_template: unknown
  target_template: unknown
  is_fallback: boolean
  reviewer: string | null
}

export interface ReleaseBatch {
  id: number
  batch_no: string
  language: string
  total_keys: number
  translated_count: number
  fallback_count: number
  created_by: string
  created_at: string
  items: ReleaseItem[]
  missing_keys?: Array<{ key: string; reason: string }>
}

export interface SamplePageItem {
  key: string
  context_tag: string
  is_fallback: boolean
  source_revision: number
  raw_template: unknown
  text: string | null
  error?: string
}

export interface SamplePage {
  page_code: string
  batch_no: string
  language: string
  variables: Record<string, unknown>
  items: SamplePageItem[]
  errors: Array<{ key: string; error: string }>
}

export interface EventRow {
  id: number
  actor: string
  action: string
  target: string
  detail: string
  created_at: string
}

export interface Stats {
  language: string
  total: number
  by_status: Record<TranslationStatus, number>
  stale_count: number
  open_suggestions: number
}

// ---------- 地区语言变体 ----------

export type RegionMode = 'uncovered' | 'override' | 'force_source'
export type Provenance =
  | 'region_override'
  | 'region_force_source'
  | 'base_inherited'
  | 'source_fallback'
  | 'flat_package'
  | 'missing_from_package'
  | 'unknown'

export interface LanguageVariantDto {
  code: string
  name: string
  kind: 'base' | 'region' | 'plain'
  parent_code: string | null
  sort_order: number
  is_enabled: boolean
  created_at: string | null
}

export interface Topology {
  base: LanguageVariantDto | null
  regions: LanguageVariantDto[]
  all: LanguageVariantDto[]
  region_page_code: string
  seed_regions: Array<{ code: string; name: string }>
}

export interface RegionOverrideDto {
  id: number
  status: TranslationStatus | 'empty'
  target_template: unknown | null
  source_revision: number
  current_revision: number
  stale: boolean
  needs_recheck: boolean
  last_translator: string | null
  last_reviewer: string | null
  updated_at: string | null
}

export interface RegionResolution {
  provenance: Provenance
  label: string
  effective_template: unknown
  preview_text: string | null
  preview_error: string | null
  is_blank: boolean
}

export interface RegionKeyRow {
  key_id: number
  key: string
  page_code: string
  context_tag: string
  description: string
  sample_data: Record<string, unknown>
  current_revision: number
  source_template: unknown
  is_deleted: boolean
  region_code: string
  mode: RegionMode
  blank_approved: boolean
  blank_approved_by: string | null
  blank_approved_at: string | null
  updated_by: string | null
  updated_at: string | null
  region_override: RegionOverrideDto | null
  base: {
    code: string
    name: string
    status: string
    target_template: unknown | null
    source_revision: number | null
    current_revision: number
    stale: boolean
    approved_current: boolean
  }
  resolution: RegionResolution
  gate_issues: Array<{ code: string; message: string }>
}

export interface RegionQueueItem {
  id: number
  region_code: string
  key_id: number
  key: string
  page_code: string | null
  status: string
  target_template: unknown | null
  source_revision: number
  current_revision: number | null
  stale: boolean
  needs_recheck: boolean
  last_translator: string | null
  last_reviewer: string | null
  updated_at: string | null
  resolution: RegionResolution | null
  source_template: unknown
  sample_data: Record<string, unknown>
}

export interface PackageSummary {
  id: number
  package_no: string
  format: string
  kind: string
  language_code: string
  version: string
  base_package_no: string | null
  base_version: string | null
  entry_count: number
  checksum: string
}

export interface GateIssue {
  region?: string
  key: string
  code: string
  message: string
}

export interface ValidationReport {
  ok: boolean
  errors: Array<{ code: string; message: string; package?: string; cycle?: string[] }>
  quarantined_entries: Array<{ package: string; key: string; code: string; message: string }>
  packages: Array<Record<string, unknown>>
  dependency_graph?: Record<string, string[]>
}

export interface ComboAccounting {
  seed_scale: {
    keys_per_region: number
    regions: number
    flat_total_text_entries: number
    overlay_base_entries: number
    overlay_region_directive_entries: number
    overlay_payload_entries_total: number
  }
  directive_counts: Record<string, number>
  base_package_no: string
  overlay_package_nos: Record<string, string>
  dependency_refs: number
  identity_pins: number
  after_one_shared_base_text_change: {
    flat: { regenerate_packages: number; text_entries_redelivered: number; per_region_full_entries: number; description: string }
    overlay: { base_package_redeliver_entries: number; region_pair_rechecks: number; reference_repins: number; description: string }
  }
}

export interface RegionCombo {
  id: number
  combo_no: string
  protocol: string
  page_code: string
  version: string
  status: 'ready' | 'blocked' | string
  total_keys: number
  created_by: string
  created_at: string
  gate_report: { issues: GateIssue[]; cleanup_candidates: Array<Record<string, unknown>>; ok?: boolean }
  validation_report: ValidationReport
  accounting: ComboAccounting
  packages: PackageSummary[]
}

export interface PackageManifestResponse {
  package: PackageSummary
  manifest: Record<string, unknown>
}

export interface ClientInstallSummary {
  record_id: number
  client_id: string
  region_code: string
  action: string
  status: string
  combo_id: number | null
  attempt_id: string | null
  package_nos: Record<string, string>
  versions: Record<string, string>
  fault: string | null
  actor: string
  detail: string
  created_at: string | null
  provenance_counts: Record<string, number>
}

export interface ClientRegionState {
  region_code: string
  region_name: string
  active: ClientInstallSummary | null
  staging: ClientInstallSummary[]
  history: ClientInstallSummary[]
}

export interface ClientState {
  client_id: string
  regions: ClientRegionState[]
  staging: ClientInstallSummary[]
  history: ClientInstallSummary[]
}

export interface InstallResult {
  interrupted?: boolean
  attempt_id?: string
  region_code?: string
  record_id?: number
  message?: string
  active?: ClientInstallSummary | null
  stage_dir?: string
  record?: ClientInstallSummary
}

export interface WithdrawResult {
  withdrawn: ClientInstallSummary | null
  restored_active: ClientInstallSummary | null
  active: ClientInstallSummary | null
  message: string
}

export interface FixtureScenario {
  name: string
  title: string
  expected_codes: string[]
  manifests: Array<Record<string, unknown>>
  report: ValidationReport
}

export interface ClientSampleItem {
  key: string
  context_tag: string
  raw_template: unknown
  provenance: Provenance | string
  blank?: boolean
  text: string | null
  error?: string
}

export interface ClientSamplePage {
  page_code: string
  region_code: string
  client_id: string
  install: {
    record_id: number
    combo_id: number | null
    package_nos: Record<string, string>
    versions: Record<string, string>
    created_at: string | null
    format: string
  }
  variables: Record<string, unknown>
  items: ClientSampleItem[]
  errors: Array<{ key: string; error: string }>
}
