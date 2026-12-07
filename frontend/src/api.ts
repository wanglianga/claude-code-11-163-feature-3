import type {
  ClientSamplePage,
  ClientState,
  FixtureScenario,
  InstallResult,
  PackageManifestResponse,
  PrefillResult,
  RegionCombo,
  RegionKeyRow,
  RegionQueueItem,
  Topology,
  ValidationReport,
  WithdrawResult,
  EventRow,
  LoginUser,
  MessageKeyDto,
  ReleaseBatch,
  SamplePage,
  Stats,
  TranslationDto,
} from './types'

const TOKEN_KEY = 'i18n_username'

export function getUsername(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setUsername(username: string | null) {
  if (username) localStorage.setItem(TOKEN_KEY, username)
  else localStorage.removeItem(TOKEN_KEY)
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const username = getUsername()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> | undefined),
  }
  if (username) headers['X-Username'] = username
  const resp = await fetch(path, { ...options, headers })
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`
    try {
      const body = await resp.json()
      detail = body.detail || detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  if (resp.status === 204) return undefined as T
  return resp.json() as Promise<T>
}

export const api = {
  login: (username: string, password: string) =>
    request<LoginUser>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  logout: () => request<{ status: string }>('/api/auth/logout', { method: 'POST' }),
  meta: () => request<{
    languages: Array<{ code: string; name: string }>
    prefill_strategies: Array<{ code: string; name: string }>
    statuses: Record<string, string>
  }>('/api/meta'),

  listKeys: (pageCode?: string, includeDeleted = false) =>
    request<MessageKeyDto[]>(
      `/api/keys?include_deleted=${includeDeleted}${pageCode ? `&page_code=${pageCode}` : ''}`,
    ),
  createKey: (payload: unknown) =>
    request<MessageKeyDto>('/api/keys', { method: 'POST', body: JSON.stringify(payload) }),
  updateKey: (id: number, payload: unknown) =>
    request<MessageKeyDto>(`/api/keys/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteKey: (id: number) =>
    request<{ is_deleted: boolean }>(`/api/keys/${id}`, { method: 'DELETE' }),
  keyHistory: (id: number) =>
    request<{
      key: string
      revisions: Array<{
        revision: number
        source_template: unknown
        context_tag: string
        change_note: string
        created_at: string
      }>
      review_records: Array<{
        action: string
        language: string
        source_revision: number
        target_template: unknown
        reviewer: string
        comment: string
        created_at: string
      }>
    }>(`/api/keys/${id}/history`),

  validateTemplate: (template: unknown) =>
    request<{ valid: boolean; type?: string; placeholders?: unknown; detail?: string }>(
      '/api/templates/validate',
      { method: 'POST', body: JSON.stringify({ template, variables: {} }) },
    ),
  renderTemplate: (template: unknown, variables: Record<string, unknown>) =>
    request<{ text: string; html_escaped: string }>('/api/templates/render', {
      method: 'POST',
      body: JSON.stringify({ template, variables }),
    }),

  translations: (language: string, status?: string, pageCode?: string) => {
    const q = new URLSearchParams({ language })
    if (status) q.set('status', status)
    if (pageCode) q.set('page_code', pageCode)
    return request<TranslationDto[]>(`/api/translations?${q.toString()}`)
  },
  stats: (language: string) => request<Stats>(`/api/stats?language=${language}`),
  saveDraft: (id: number, target_template: unknown) =>
    request<TranslationDto>(`/api/translations/${id}/draft`, {
      method: 'PUT',
      body: JSON.stringify({ target_template }),
    }),
  submit: (id: number) =>
    request<TranslationDto>(`/api/translations/${id}/submit`, { method: 'POST' }),
  review: (id: number, approve: boolean, comment: string) =>
    request<TranslationDto>(
      `/api/translations/${id}/review?approve=${approve}`,
      { method: 'POST', body: JSON.stringify({ comment }) },
    ),
  prefill: (language: string, strategy: string) =>
    request<PrefillResult>('/api/prefill', {
      method: 'POST',
      body: JSON.stringify({ language, strategy }),
    }),
  suggestions: (language: string) =>
    request<
      Array<{
        target_key: string
        donor_key: string
        language: string
        strategy: string
        target_template: unknown
        applied: boolean
        created_at: string
      }>
    >(`/api/suggestions?language=${language}`),

  createRelease: (language: string) =>
    request<ReleaseBatch>('/api/releases', {
      method: 'POST',
      body: JSON.stringify({ language }),
    }),
  listReleases: () => request<ReleaseBatch[]>('/api/releases'),
  getRelease: (id: number) => request<ReleaseBatch>(`/api/releases/${id}`),
  releasePackage: (id: number) =>
    request<{
      batch_no: string
      language: string
      messages: Record<string, unknown>
      fallback_keys: string[]
    }>(`/api/releases/${id}/package`),

  samplePage: (pageCode: string, batchId: number, variables: Record<string, unknown>) =>
    request<SamplePage>(
      `/api/sample-pages/${pageCode}?batch_id=${batchId}&variables=${encodeURIComponent(
        JSON.stringify(variables),
      )}`,
    ),

  events: (limit = 100) => request<EventRow[]>(`/api/events?limit=${limit}`),

  // ---------- 地区语言变体 ----------
  topology: () => request<Topology>('/api/regions/topology'),
  setBaseVariant: (code: string, name: string) =>
    request<Topology['base']>('/api/regions/base', {
      method: 'POST',
      body: JSON.stringify({ code, name }),
    }),
  addRegion: (code: string, name: string) =>
    request<Topology['regions'][number]>('/api/regions/variants', {
      method: 'POST',
      body: JSON.stringify({ code, name }),
    }),
  setRegionParent: (code: string, parentCode: string) =>
    request<Topology['regions'][number]>(`/api/regions/variants/${encodeURIComponent(code)}/parent`, {
      method: 'PUT',
      body: JSON.stringify({ parent_code: parentCode }),
    }),
  regionKeys: (region: string, pageCode = 'region', includeDeleted = false) =>
    request<RegionKeyRow[]>(
      `/api/regions/${encodeURIComponent(region)}/keys?page_code=${pageCode}${
        includeDeleted ? '&include_deleted=true' : ''
      }`,
    ),
  setRegionDecision: (region: string, keyId: number, mode: 'uncovered' | 'force_source') =>
    request<RegionKeyRow>(
      `/api/regions/${encodeURIComponent(region)}/keys/${keyId}/decision`,
      { method: 'PUT', body: JSON.stringify({ mode }) },
    ),
  saveRegionOverride: (region: string, keyId: number, targetTemplate: unknown) =>
    request<RegionKeyRow>(
      `/api/regions/${encodeURIComponent(region)}/keys/${keyId}/override`,
      { method: 'PUT', body: JSON.stringify({ target_template: targetTemplate }) },
    ),
  approveBlank: (region: string, keyId: number, approved: boolean, comment = '') =>
    request<RegionKeyRow>(
      `/api/regions/${encodeURIComponent(region)}/keys/${keyId}/blank-approval`,
      { method: 'POST', body: JSON.stringify({ approved, comment }) },
    ),
  regionReviewQueue: (region?: string) =>
    request<RegionQueueItem[]>(
      `/api/regions/review-queue/list${region ? `?region_code=${encodeURIComponent(region)}` : ''}`,
    ),
  submitRegionOverride: (overrideId: number) =>
    request<RegionQueueItem>(`/api/regions/overrides/${overrideId}/submit`, { method: 'POST' }),
  reviewRegionOverride: (overrideId: number, approve: boolean, comment: string) =>
    request<RegionQueueItem>(
      `/api/regions/overrides/${overrideId}/review?approve=${approve}`,
      { method: 'POST', body: JSON.stringify({ comment }) },
    ),
  createCombo: (pageCode = 'region') =>
    request<RegionCombo>('/api/regions/combos', {
      method: 'POST',
      body: JSON.stringify({ page_code: pageCode }),
    }),
  listCombos: () => request<RegionCombo[]>('/api/regions/combos/list'),
  getCombo: (id: number) => request<RegionCombo>(`/api/regions/combos/${id}`),
  packageManifest: (packageId: number) =>
    request<PackageManifestResponse>(`/api/regions/packages/${packageId}/manifest`),

  // ---------- 客户端安装模拟 ----------
  clientState: (clientId = 'web-demo') =>
    request<ClientState>(`/api/client/state?client_id=${encodeURIComponent(clientId)}`),
  clientInstallCombo: (
    region: string,
    comboId: number,
    fault?: 'disconnect_after_stage',
    clientId = 'web-demo',
  ) =>
    request<InstallResult>('/api/client/install', {
      method: 'POST',
      body: JSON.stringify({ region_code: region, combo_id: comboId, fault: fault ?? null, client_id: clientId }),
    }),
  clientInstallManifests: (region: string, manifests: Array<Record<string, unknown>>, clientId = 'web-demo') =>
    request<InstallResult>('/api/client/install', {
      method: 'POST',
      body: JSON.stringify({ region_code: region, manifests, client_id: clientId }),
    }),
  commitAttempt: (attemptId: string, clientId = 'web-demo') =>
    request<InstallResult>(`/api/client/attempts/${encodeURIComponent(attemptId)}/commit`, {
      method: 'POST',
      body: JSON.stringify({ client_id: clientId }),
    }),
  abortAttempt: (attemptId: string, clientId = 'web-demo') =>
    request<{ aborted: string; active: ClientState['regions'][number]['active'] }>(
      `/api/client/attempts/${encodeURIComponent(attemptId)}/abort`,
      { method: 'POST', body: JSON.stringify({ client_id: clientId }) },
    ),
  clientWithdraw: (region: string, clientId = 'web-demo') =>
    request<WithdrawResult>('/api/client/withdraw', {
      method: 'POST',
      body: JSON.stringify({ region_code: region, client_id: clientId }),
    }),
  validateBundle: (manifests: Array<Record<string, unknown>>) =>
    request<ValidationReport>('/api/client/validate-bundle', {
      method: 'POST',
      body: JSON.stringify({ manifests }),
    }),
  clientFixtures: () => request<FixtureScenario[]>('/api/client/fixtures'),
  clientSamplePage: (region: string, pageCode: string, variables: Record<string, unknown>) =>
    request<ClientSamplePage>(
      `/api/client/sample/${pageCode}?region_code=${encodeURIComponent(region)}&variables=${encodeURIComponent(
        JSON.stringify(variables),
      )}`,
    ),
}
