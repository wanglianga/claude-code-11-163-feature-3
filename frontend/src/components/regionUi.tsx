import type { Provenance, RegionMode } from '../types'

export const PROVENANCE_LABEL: Record<string, string> = {
  region_override: '来自地区译文',
  region_force_source: '地区明确回原文',
  base_inherited: '继承基础译文',
  source_fallback: '基础缺译·回原文',
  flat_package: '平包文本',
  missing_from_package: '不在已装包',
  unknown: '未知来源',
}

export function ProvenanceBadge({ provenance }: { provenance: string | null | undefined }) {
  const p = (provenance ?? 'unknown') as Provenance
  const label = PROVENANCE_LABEL[p] ?? p
  return <span className={`badge prov prov-${p}`}>{label}</span>
}

export const MODE_LABEL: Record<RegionMode, string> = {
  uncovered: '未覆盖·继承',
  override: '明确地区译文',
  force_source: '明确回原文',
}

export function ModeBadge({ mode }: { mode: RegionMode | string }) {
  return <span className={`badge mode mode-${mode}`}>{MODE_LABEL[mode as RegionMode] ?? mode}</span>
}

export function comboStatusBadge(status: string) {
  if (status === 'ready') return <span className="badge approved">可安装 ready</span>
  if (status === 'blocked') return <span className="badge fallback">内容门阻断 blocked</span>
  return <span className="badge empty">{status}</span>
}

export function formatPkgNos(nos: Record<string, string> | undefined): string {
  if (!nos) return '—'
  return Object.entries(nos)
    .map(([k, v]) => `${k}:${v}`)
    .join(' ｜ ')
}
