import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import type { LoginUser, RegionKeyRow, RegionQueueItem, Topology } from '../types'
import { prettyJson, tryParseJson } from './shared'
import { ModeBadge, ProvenanceBadge } from './regionUi'

type TabKey = 'topology' | 'keys' | 'queue'

export default function RegionPage({ user }: { user: LoginUser }) {
  const roles = user.roles
  const canPm = roles.includes('pm')
  const canTrans = roles.includes('translator')
  const canRev = roles.includes('reviewer')

  const [tab, setTab] = useState<TabKey>('keys')
  const [topo, setTopo] = useState<Topology | null>(null)
  const [region, setRegion] = useState('zh-TW')
  const [rows, setRows] = useState<RegionKeyRow[]>([])
  const [queue, setQueue] = useState<RegionQueueItem[]>([])
  const [queueRegion, setQueueRegion] = useState('')
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [query, setQuery] = useState('')
  const [modeFilter, setModeFilter] = useState('')
  const [editor, setEditor] = useState<RegionKeyRow | null>(null)

  const loadTopo = useCallback(async () => {
    setTopo(await api.topology())
  }, [])
  const loadRows = useCallback(async () => {
    setRows(await api.regionKeys(region))
  }, [region])
  const loadQueue = useCallback(async () => {
    setQueue(await api.regionReviewQueue(queueRegion || undefined))
  }, [queueRegion])

  useEffect(() => {
    loadTopo().catch((e) => setError(e.message))
  }, [loadTopo])
  useEffect(() => {
    if (tab === 'keys') loadRows().catch((e) => setError(e.message))
  }, [tab, loadRows])
  useEffect(() => {
    if (tab === 'queue') loadQueue().catch((e) => setError(e.message))
  }, [tab, loadQueue])

  async function reloadRow(rc: string, keyId: number): Promise<RegionKeyRow | null> {
    const list = await api.regionKeys(rc)
    const fresh = list.find((r) => r.key_id === keyId) ?? null
    setEditor(fresh)
    loadRows().catch(() => undefined)
    loadQueue().catch(() => undefined)
    return fresh
  }

  function closeEditor() {
    setEditor(null)
    loadRows().catch((e) => setError(e.message))
    loadQueue().catch((e) => setError(e.message))
  }

  const stats = useMemo(() => {
    const c = { uncovered: 0, override: 0, force_source: 0, recheck: 0, blank: 0 }
    for (const r of rows) {
      c[r.mode] += 1
      if (r.region_override?.needs_recheck) c.recheck += 1
      if (r.resolution.is_blank) c.blank += 1
    }
    return c
  }, [rows])

  const filtered = useMemo(
    () =>
      rows.filter(
        (r) =>
          (!query || r.key.toLowerCase().includes(query.toLowerCase())) &&
          (!modeFilter || r.mode === modeFilter),
      ),
    [rows, query, modeFilter],
  )

  const queuePending = queue.filter((q) => q.status === 'submitted').length
  const queueRecheck = queue.filter((q) => q.needs_recheck).length

  return (
    <div>
      <div className="page-head">
        <h2>地区语言变体管理</h2>
        <span className="hint">
          一个基础语言 + 多个地区 · 三态逐键决策（未覆盖继承 / 明确地区译文 / 明确回原文）· 每处来源可解释
        </span>
      </div>

      {info && <div className="notice ok">{info}</div>}
      {error && <div className="notice err">{error}</div>}

      <div className="pill-tabs">
        <button className={tab === 'keys' ? 'active' : ''} onClick={() => setTab('keys')}>
          逐键覆盖与来源预览
        </button>
        <button className={tab === 'queue' ? 'active' : ''} onClick={() => setTab('queue')}>
          地区覆盖审核队列
          {queuePending > 0 && <span className="tab-count">{queuePending}</span>}
        </button>
        <button className={tab === 'topology' ? 'active' : ''} onClick={() => setTab('topology')}>
          基础 / 地区关系
        </button>
      </div>

      {tab === 'topology' && (
        <TopologyTab
          topo={topo}
          canPm={canPm}
          onChanged={async () => {
            await loadTopo()
            setInfo('语言拓扑已更新')
          }}
          onError={setError}
        />
      )}

      {tab === 'keys' && (
        <div className="panel">
          <div className="toolbar">
            <label>
              地区变体
              <select value={region} onChange={(e) => setRegion(e.target.value)}>
                {topo?.regions.map((r) => (
                  <option key={r.code} value={r.code}>
                    {r.code} · {r.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              按键过滤
              <input type="text" value={query} placeholder="如 rv.glossary.01" onChange={(e) => setQuery(e.target.value)} />
            </label>
            <label>
              状态
              <select value={modeFilter} onChange={(e) => setModeFilter(e.target.value)}>
                <option value="">全部</option>
                <option value="uncovered">未覆盖·继承</option>
                <option value="override">明确地区译文</option>
                <option value="force_source">明确回原文</option>
              </select>
            </label>
            <span className="stat-chips">
              <span className="chip chip-base">未覆盖 {stats.uncovered}</span>
              <span className="chip chip-region">地区译文 {stats.override}</span>
              <span className="chip chip-source">回原文 {stats.force_source}</span>
              {stats.recheck > 0 && <span className="chip chip-warn">待语义重核 {stats.recheck}</span>}
              {stats.blank > 0 && <span className="chip chip-warn">批准空白 {stats.blank}</span>}
            </span>
          </div>

          <div className="notice info">
            解析优先级：地区明确状态优先 → 未覆盖取配对基础译文 → 基础缺译回原文。地区审核人的
            「明确回原文」在基础后来补译后仍然生效；改回「未覆盖」才恢复继承。空串必须经 PM 批准为确实空白。
          </div>

          <table>
            <thead>
              <tr>
                <th>键</th>
                <th>原文</th>
                <th>当前最终文本（示例渲染）</th>
                <th>地区状态 / 来源</th>
                <th>覆盖稿</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((r) => (
                <tr key={r.key_id} className={r.region_override?.needs_recheck ? 'row-recheck' : undefined}>
                  <td className="mono">
                    {r.key}
                    {r.is_deleted && <span className="badge fallback">已删键</span>}
                  </td>
                  <td className="mono cell-template">{prettyJson(r.source_template)}</td>
                  <td>
                    <div className="rendered-text compact">{r.resolution.preview_text ?? '—'}</div>
                    {r.resolution.preview_error && <div className="err-text">{r.resolution.preview_error}</div>}
                  </td>
                  <td>
                    <ModeBadge mode={r.mode} />
                    <br />
                    <ProvenanceBadge provenance={r.resolution.provenance} />
                    {r.resolution.is_blank && <div className="muted" style={{ fontSize: 12 }}>空白（产品批准）</div>}
                  </td>
                  <td>
                    {r.region_override ? (
                      <>
                        <span className={`badge ${r.region_override.status}`}>{r.region_override.status}</span>
                        {r.region_override.needs_recheck && (
                          <>
                            <br />
                            <span className="badge stale">待重核</span>
                          </>
                        )}
                        {r.region_override.stale && !r.region_override.needs_recheck && (
                          <br />
                        )}
                        <div className="muted" style={{ fontSize: 12 }}>
                          v{r.region_override.source_revision}→当前 v{r.current_revision}
                        </div>
                      </>
                    ) : (
                      <span className="muted">无覆盖稿（走继承）</span>
                    )}
                  </td>
                  <td>
                    <button className="btn small" onClick={() => setEditor(r)}>
                      编辑 / 解释
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {filtered.length === 0 && <div className="muted" style={{ padding: 16 }}>没有匹配的键</div>}
        </div>
      )}

      {tab === 'queue' && (
        <div className="panel">
          <div className="toolbar">
            <label>
              地区
              <select value={queueRegion} onChange={(e) => setQueueRegion(e.target.value)}>
                <option value="">全部地区</option>
                {topo?.regions.map((r) => (
                  <option key={r.code} value={r.code}>
                    {r.code} · {r.name}
                  </option>
                ))}
              </select>
            </label>
            <span className="muted">
              待审核 <b style={{ color: 'var(--primary)' }}>{queuePending}</b> ｜ 原文改版后待语义重核{' '}
              <b style={{ color: 'var(--danger)' }}>{queueRecheck}</b>
            </span>
          </div>
          <table>
            <thead>
              <tr>
                <th>地区</th>
                <th>键</th>
                <th>原文</th>
                <th>地区译文</th>
                <th>状态</th>
                <th>译者 / 审核人</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {queue.map((q) => (
                <tr key={q.id} style={q.status === 'submitted' ? { background: '#f4f8ff' } : undefined}>
                  <td>{q.region_code}</td>
                  <td className="mono">{q.key}</td>
                  <td className="mono cell-template">{prettyJson(q.source_template)}</td>
                  <td className="mono cell-template">{prettyJson(q.target_template)}</td>
                  <td>
                    <span className={`badge ${q.status}`}>{q.status}</span>
                    {q.needs_recheck && (
                      <>
                        <br />
                        <span className="badge stale">待语义重核</span>
                      </>
                    )}
                  </td>
                  <td>
                    {q.last_translator || '—'} / {q.last_reviewer || '—'}
                  </td>
                  <td>
                    <button
                      className="btn small"
                      onClick={async () => {
                        try {
                          if (queueRegion !== q.region_code) setQueueRegion(q.region_code)
                          const list = await api.regionKeys(q.region_code)
                          const row = list.find((r) => r.key_id === q.key_id)
                          if (row) setEditor(row)
                          else setError('找不到该键的地区行')
                        } catch (e) {
                          setError((e as Error).message)
                        }
                      }}
                    >
                      审核处理
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {queue.length === 0 && (
            <div className="muted" style={{ padding: 16 }}>
              暂无待审或待重核的地区覆盖稿。种子中 30 条地区特译均已批准；可在「逐键覆盖」里编辑后送审。
            </div>
          )}
        </div>
      )}

      {editor && (
        <RegionEditorModal
          key={editor.key_id + editor.region_code}
          row={editor}
          canPm={canPm}
          canTrans={canTrans}
          canRev={canRev}
          onClose={closeEditor}
          onReload={reloadRow}
          notify={setInfo}
        />
      )}
    </div>
  )
}

// ---------- 拓扑 Tab ----------

function TopologyTab({
  topo,
  canPm,
  onChanged,
  onError,
}: {
  topo: Topology | null
  canPm: boolean
  onChanged: () => Promise<void>
  onError: (msg: string) => void
}) {
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)

  async function addRegion() {
    if (!code.trim() || !name.trim()) {
      onError('地区码与名称都不能为空（如 zh-MO / 繁體中文（澳門））')
      return
    }
    setBusy(true)
    try {
      await api.addRegion(code.trim(), name.trim())
      setCode('')
      setName('')
      await onChanged()
    } catch (e) {
      onError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <div className="panel">
        <h3>基础 — 地区依赖关系（地区只许指向一个基础，禁止成环）</h3>
        <div className="topo-graph">
          {topo?.base ? (
            <div className="topo-node base-node">
              <div className="topo-code mono">{topo.base.code}</div>
              <div className="topo-name">{topo.base.name}</div>
              <span className="badge approved">项目唯一基础语言</span>
            </div>
          ) : (
            <div className="notice warn">尚未指定基础语言</div>
          )}
          <div className="topo-links">
            {(topo?.regions ?? []).map((r) => (
              <div key={r.code} className="topo-edge">
                <div className="topo-arrow">↑ parent</div>
                <div className="topo-node region-node">
                  <div className="topo-code mono">{r.code}</div>
                  <div className="topo-name">{r.name}</div>
                  <span className="badge ctx">地区变体 → {r.parent_code}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className="notice info" style={{ marginTop: 12 }}>
          服务端强制：地区的父节点必须是当前唯一基础语言，重复语言码 409，父链成环返回 422；
          语言包层面的「缺基础包 / 引用错版本 / 依赖环」校验在「语言包客户端」页的校验实验室与
          <code>client_sim</code> 模拟器中演示。
        </div>
      </div>

      {canPm && (
        <div className="panel">
          <h3>添加地区变体（自动挂到当前基础语言）</h3>
          <div className="toolbar">
            <label>
              地区码
              <input type="text" value={code} placeholder="zh-MO" onChange={(e) => setCode(e.target.value)} />
            </label>
            <label>
              显示名
              <input type="text" value={name} placeholder="繁體中文（澳門）" onChange={(e) => setName(e.target.value)} />
            </label>
            <button className="btn" disabled={busy} onClick={addRegion}>
              添加地区
            </button>
          </div>
          <div className="muted">
            种子固定三个地区：zh-TW 台湾、zh-HK 香港、zh-SG 新加坡；各 100 键中 10 条特有覆盖、90 条继承基础。
          </div>
        </div>
      )}
    </div>
  )
}

// ---------- 逐键编辑/审核弹窗 ----------

function RegionEditorModal({
  row: initial,
  canPm,
  canTrans,
  canRev,
  onClose,
  onReload,
  notify,
}: {
  row: RegionKeyRow
  canPm: boolean
  canTrans: boolean
  canRev: boolean
  onClose: () => void
  onReload: (rc: string, keyId: number) => Promise<RegionKeyRow | null>
  notify: (msg: string) => void
}) {
  const [row, setRow] = useState<RegionKeyRow>(initial)
  const [draft, setDraft] = useState(
    initial.region_override?.target_template != null
      ? prettyJson(initial.region_override.target_template)
      : initial.mode === 'override'
        ? prettyJson(initial.resolution.effective_template)
        : prettyJson(initial.base.target_template ?? initial.source_template),
  )
  const [comment, setComment] = useState('')
  const [localError, setLocalError] = useState('')
  const [busy, setBusy] = useState(false)
  const [renders, setRenders] = useState<Array<{ side: string; text?: string; error?: string }>>([])

  const rc = row.region_code
  const kid = row.key_id
  const ov = row.region_override

  async function refresh() {
    const fresh = await onReload(rc, kid)
    if (fresh) setRow(fresh)
  }

  async function act(fn: () => Promise<unknown>, okMsg: string) {
    setLocalError('')
    setBusy(true)
    try {
      await fn()
      await refresh()
      notify(okMsg)
    } catch (e) {
      setLocalError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function decide(mode: 'uncovered' | 'force_source') {
    await act(
      () => api.setRegionDecision(rc, kid, mode),
      mode === 'force_source'
        ? `${row.key} 已设为「明确回原文」：基础以后补译也不覆盖`
        : `${row.key} 已恢复「未覆盖」：重新继承配对基础译文`,
    )
  }

  async function saveOverride() {
    const parsed = tryParseJson(draft)
    if (!parsed.ok) {
      setLocalError(`地区译文不是合法 JSON：${parsed.error}`)
      return
    }
    await act(
      () => api.saveRegionOverride(rc, kid, parsed.value),
      `${row.key} 地区译文已保存为草稿（须送审并经另一位审核人批准才进包）`,
    )
  }

  async function approveBlank() {
    await act(
      () => api.approveBlank(rc, kid, true, 'PM 在地区键编辑器确认该键确实应空白'),
      `${row.key} 的空字符串已获产品批准为合法空白`,
    )
  }

  async function submit() {
    if (!ov) return
    await act(() => api.submitRegionOverride(ov.id), `${row.key} 地区译文已提交审核`)
  }

  async function review(approve: boolean) {
    if (!ov) return
    await act(
      () => api.reviewRegionOverride(ov.id, approve, comment),
      approve ? `${row.key} 地区译文已批准` : `${row.key} 地区译文已退回译者`,
    )
    setComment('')
  }

  async function doRender() {
    const parsed = tryParseJson(draft)
    if (!parsed.ok) {
      setLocalError(`译文 JSON 不合法，无法渲染：${parsed.error}`)
      return
    }
    setLocalError('')
    const out: Array<{ side: string; text?: string; error?: string }> = []
    for (const [side, tpl] of [
      ['当前原文', row.source_template],
      ['配对基础译文', row.base.target_template ?? row.source_template],
      ['地区编辑稿', parsed.value],
    ] as const) {
      try {
        const r = await api.renderTemplate(tpl, row.sample_data)
        out.push({ side, text: r.text })
      } catch (e) {
        out.push({ side, error: (e as Error).message })
      }
    }
    setRenders(out)
  }

  const draftIsBlank = (() => {
    const p = tryParseJson(draft)
    return p.ok && p.value === ''
  })()

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3>
            {row.key} · {rc}
          </h3>
          <button className="btn small ghost" onClick={onClose}>
            关闭
          </button>
        </div>

        <div className="notice info">{row.resolution.label}</div>
        {localError && <div className="notice err">{localError}</div>}

        <div className="grid2">
          <div>
            <div className="form-row">
              <label>当前原文模板（v{row.current_revision}）</label>
              <div className="raw-template">{prettyJson(row.source_template)}</div>
            </div>
            <div className="form-row">
              <label>配对基础 {row.base.code} 译文（状态 {row.base.status}
                {row.base.approved_current ? '·当前已批' : '·不可直接继承'}）</label>
              <div className="raw-template">
                {row.base.target_template == null ? '（无）' : prettyJson(row.base.target_template)}
              </div>
            </div>
            <div className="form-row">
              <label>地区译文编辑（JSON 模板；普通文本写 `"译文"`，空串写 `""`）</label>
              <textarea rows={6} value={draft} onChange={(e) => setDraft(e.target.value)} />
            </div>
            <div className="toolbar" style={{ marginBottom: 8 }}>
              {canTrans && (
                <button className="btn small" disabled={busy} onClick={saveOverride}>
                  保存地区译文（设为明确地区译文）
                </button>
              )}
              <button className="btn small secondary" onClick={doRender}>
                用示例数据渲染对照
              </button>
              {draftIsBlank && !row.blank_approved && canPm && (
                <button className="btn small danger" disabled={busy} onClick={approveBlank}>
                  PM 批准此空串为确实空白
                </button>
              )}
              {row.blank_approved && <span className="badge approved">空串已经 PM 批准</span>}
            </div>
            {draftIsBlank && !row.blank_approved && (
              <div className="notice warn">
                空字符串不能当作删除：未经 PM 产品批准，保存会被程序阻断（BLANK_NOT_APPROVED）。
              </div>
            )}
            {renders.length > 0 && (
              <div>
                {renders.map((r, i) => (
                  <div key={i} className="preview-box" style={{ marginBottom: 8 }}>
                    <div className="muted">{r.side}</div>
                    {r.error ? <div className="err-text">{r.error}</div> : <div className="rendered-text">{r.text}</div>}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div>
            <div className="form-row">
              <label>地区状态（两个决定都实际可用）</label>
              <div className="decision-stack">
                <button
                  className={`btn small ${row.mode === 'uncovered' ? '' : 'secondary'}`}
                  disabled={busy || !canRev && !canTrans}
                  onClick={() => decide('uncovered')}
                >
                  恢复未覆盖（继承基础）
                </button>
                <button
                  className={`btn small ${row.mode === 'force_source' ? '' : 'secondary'}`}
                  disabled={busy || !canRev && !canTrans}
                  onClick={() => decide('force_source')}
                >
                  设为明确回原文
                </button>
                <ModeBadge mode={row.mode} />
                <ProvenanceBadge provenance={row.resolution.provenance} />
              </div>
              <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
                「明确回原文」是地区审核人的正式决定：基础之后补译也继续显示原文；只有点「恢复未覆盖」才回到继承链。
              </div>
            </div>

            <div className="form-row">
              <label>地区覆盖稿审核流</label>
              {ov ? (
                <div className="review-stack">
                  <div>
                    <span className={`badge ${ov.status}`}>{ov.status}</span>
                    {ov.needs_recheck && <span className="badge stale">原文改版·待语义重核</span>}
                    {ov.stale && !ov.needs_recheck && <span className="badge stale">基于旧原文 v{ov.source_revision}</span>}
                  </div>
                  <div className="muted" style={{ fontSize: 12 }}>
                    译者 {ov.last_translator || '—'} ｜ 审核人 {ov.last_reviewer || '—'}
                  </div>
                  {ov.status === 'draft' && canTrans && (
                    <button className="btn small" disabled={busy} onClick={submit}>
                      提交审核
                    </button>
                  )}
                  {ov.status === 'submitted' && canRev && (
                    <>
                      <input
                        type="text"
                        placeholder="审核意见（退回时写明原因）"
                        value={comment}
                        onChange={(e) => setComment(e.target.value)}
                      />
                      <div className="toolbar" style={{ margin: 0 }}>
                        <button className="btn small danger" disabled={busy} onClick={() => review(false)}>
                          退回改译
                        </button>
                        <button className="btn small" disabled={busy} onClick={() => review(true)}>
                          批准（确认语义相符）
                        </button>
                      </div>
                    </>
                  )}
                  {ov.status === 'approved' && ov.needs_recheck && (
                    <div className="notice warn">
                      原文已变更：请译者按新原文重新保存并送审，审核人核对语义后批准，重核标记才会清除。
                    </div>
                  )}
                  {ov.status === 'approved' && !ov.needs_recheck && (
                    <div className="ok-text">已批准且对应当前原文版本，可进入发布组合。</div>
                  )}
                  {!canTrans && !canRev && <div className="muted">当前账号角色只能查看。</div>}
                </div>
              ) : (
                <div className="muted">尚无地区覆盖稿：在左侧编辑译文并保存即创建。</div>
              )}
            </div>

            <div className="form-row">
              <label>该键的门控问题（发布组合据此阻断）</label>
              {row.gate_issues.length === 0 ? (
                <div className="ok-text">无</div>
              ) : (
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {row.gate_issues.map((g, i) => (
                    <li key={i} className="err-text">
                      [{g.code}] {g.message}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
