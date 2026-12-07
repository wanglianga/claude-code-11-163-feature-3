import { Fragment, useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type {
  ClientSamplePage,
  ClientState,
  FixtureScenario,
  LoginUser,
  RegionCombo,
  ValidationReport,
} from '../types'
import { prettyJson } from './shared'
import { comboStatusBadge, formatPkgNos, ProvenanceBadge } from './regionUi'

const DEFAULT_VARS = JSON.stringify(
  {
    name: 'Ada', count: 3, folder: '文档', amount: '¥128', channel: '产品群',
    page: 2, total: 10, code: '482910', date: '2026-12-07', workspace: '本地化项目',
  },
  null,
  2,
)

export default function ClientPage({ user }: { user: LoginUser }) {
  const canPm = user.roles.includes('pm')
  const [combos, setCombos] = useState<RegionCombo[]>([])
  const [state, setState] = useState<ClientState | null>(null)
  const [fixtures, setFixtures] = useState<FixtureScenario[]>([])
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState('')
  const [selectedCombo, setSelectedCombo] = useState<number | ''>('')
  const [expanded, setExpanded] = useState<number | null>(null)

  const [labName, setLabName] = useState('overlay_valid')
  const [labReport, setLabReport] = useState<ValidationReport | null>(null)
  const [labRegion, setLabRegion] = useState('zh-TW')

  const [sampleRegion, setSampleRegion] = useState('zh-TW')
  const [varsText, setVarsText] = useState(DEFAULT_VARS)
  const [sample, setSample] = useState<ClientSamplePage | null>(null)

  const loadAll = useCallback(async () => {
    const [cs, st, fx] = await Promise.all([
      api.listCombos(),
      api.clientState(),
      api.clientFixtures(),
    ])
    setCombos(cs)
    setState(st)
    setFixtures(fx)
    setSelectedCombo((cur) => cur === '' && cs.length > 0 ? cs[0].id : cur)
  }, [])

  useEffect(() => {
    loadAll().catch((e) => setError(e.message))
  }, [loadAll])

  async function refreshAll(msg?: string) {
    await loadAll()
    if (msg) setInfo(msg)
  }

  async function createCombo() {
    setError('')
    setInfo('')
    setBusy('combo')
    try {
      const c = await api.createCombo('region')
      await refreshAll(
        `组合 ${c.combo_no} 已生成（${c.status}）：基础 ${c.accounting.seed_scale.overlay_base_entries} 条 + 地区差异 ${c.accounting.seed_scale.overlay_region_directive_entries} 条`,
      )
      setSelectedCombo(c.id)
      setExpanded(c.id)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy('')
    }
  }

  async function installCombo(region: string, fault?: 'disconnect_after_stage') {
    if (selectedCombo === '') {
      setError('请先选择一个发布组合')
      return
    }
    setError('')
    setInfo('')
    setBusy(`install-${region}`)
    try {
      const r = await api.clientInstallCombo(region, Number(selectedCombo), fault)
      if (r.interrupted) {
        setInfo(`【模拟断连】${r.message}；暂存尝试 ${r.attempt_id}，旧组合继续可用，可在下方「重试提交」`)
      } else {
        setInfo(`安装成功：${region} 实际包号 ${formatPkgNos(r.active?.package_nos)}（记录 #${r.active?.record_id}）`)
      }
      await loadAll()
      if (!fault) await loadSample(region)
    } catch (e) {
      setError((e as Error).message)
      await loadAll()
    } finally {
      setBusy('')
    }
  }

  async function commitAttempt(aid: string, region: string) {
    setError('')
    try {
      const r = await api.commitAttempt(aid)
      setInfo(`暂存 ${aid} 已原子提交：${r.message ?? ''}`)
      await loadAll()
      await loadSample(region)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function abortAttempt(aid: string) {
    setError('')
    try {
      await api.abortAttempt(aid)
      setInfo(`暂存 ${aid} 已放弃并清理，生效组合不变`)
      await loadAll()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function withdraw(region: string) {
    setError('')
    setInfo('')
    try {
      const r = await api.clientWithdraw(region)
      setInfo(`${r.message}；回退包号 ${formatPkgNos(r.restored_active?.package_nos)}`)
      await loadAll()
      await loadSample(region)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function runLab(name: string) {
    setLabName(name)
    setError('')
    const f = fixtures.find((x) => x.name === name)
    if (!f) return
    try {
      setLabReport(await api.validateBundle(f.manifests))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  useEffect(() => {
    if (fixtures.length > 0 && !labReport) void runLab('overlay_valid')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fixtures])

  async function installFixture() {
    const f = fixtures.find((x) => x.name === labName)
    if (!f) return
    setError('')
    setInfo('')
    setBusy('fixture-install')
    try {
      const r = await api.clientInstallManifests(labRegion, f.manifests)
      if (r.interrupted) {
        setInfo(`夹具安装中断：${r.attempt_id}`)
      } else {
        setInfo(`夹具 ${labName} 已安装到 ${labRegion}：${formatPkgNos(r.active?.package_nos)}`)
      }
      await loadAll()
      await loadSample(labRegion)
    } catch (e) {
      setError(`夹具安装被客户端拒绝：${(e as Error).message}`)
    } finally {
      setBusy('')
    }
  }

  async function downloadManifest(packageId: number, packageNo: string) {
    try {
      const resp = await api.packageManifest(packageId)
      const blob = new Blob([prettyJson(resp.manifest)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${packageNo}.json`
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function loadSample(region: string = sampleRegion) {
    let variables: Record<string, unknown>
    try {
      variables = JSON.parse(varsText) as Record<string, unknown>
    } catch (e) {
      setError(`示例变量不是合法 JSON：${(e as Error).message}`)
      return
    }
    setError('')
    try {
      setSample(await api.clientSamplePage(region, 'region', variables))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  useEffect(() => {
    void loadSample(sampleRegion)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sampleRegion])

  const labFixture: FixtureScenario | undefined = fixtures.find((f) => f.name === labName)
  const regionCodes = state?.regions.map((r) => r.region_code) ?? ['zh-TW', 'zh-HK', 'zh-SG']
  const comboById = new Map(combos.map((c) => [c.id, c]))

  return (
    <div>
      <div className="page-head">
        <h2>发布组合与语言包客户端</h2>
        <span className="hint">
          所选生成协议 overlay-v1（基础包+地区覆盖）· 客户端同时可读 flat-v1 · 原子安装 / 断连保旧 / 撤回回退
        </span>
      </div>

      {info && <div className="notice ok">{info}</div>}
      {error && <div className="notice err">{error}</div>}

      {/* ============ 发布组合 ============ */}
      <div className="panel">
        <div className="toolbar">
          <h3 style={{ margin: 0 }}>发布组合（PM 生成，含依赖校验与内容门）</h3>
          {canPm ? (
            <button className="btn" disabled={busy === 'combo'} onClick={createCombo}>
              {busy === 'combo' ? '生成中…' : '生成新发布组合'}
            </button>
          ) : (
            <span className="muted">仅 PM 可生成组合；当前账号可安装与校验</span>
          )}
          <label>
            安装目标组合
            <select value={selectedCombo} onChange={(e) => setSelectedCombo(Number(e.target.value))}>
              {combos.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.combo_no}（{c.version} · {c.status}）
                </option>
              ))}
            </select>
          </label>
        </div>

        <table>
          <thead>
            <tr>
              <th>组合号</th>
              <th>版本/协议</th>
              <th>状态</th>
              <th>包（条目数）</th>
              <th>门控/校验</th>
              <th>创建人/时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {combos.map((c) => (
              <Fragment key={c.id}>
                <tr style={expanded === c.id ? { background: '#f6f8ff' } : undefined}>
                  <td className="mono">{c.combo_no}</td>
                  <td>
                    {c.version}
                    <br />
                    <span className="muted">{c.protocol}</span>
                  </td>
                  <td>{comboStatusBadge(c.status)}</td>
                  <td>
                    {c.packages.map((p) => (
                      <div key={p.id} className="mono" style={{ fontSize: 12 }}>
                        {p.kind === 'base' ? '基础' : p.language_code}：{p.entry_count} 条
                      </div>
                    ))}
                  </td>
                  <td>
                    <span className={c.gate_report.issues.length ? 'err-text' : 'ok-text'}>
                      内容门 {c.gate_report.issues.length}
                    </span>
                    <br />
                    <span className={c.validation_report.ok ? 'ok-text' : 'err-text'}>
                      依赖校验 {c.validation_report.ok ? '通过' : `${c.validation_report.errors.length} 错`}
                    </span>
                    {c.gate_report.cleanup_candidates.length > 0 && (
                      <>
                        <br />
                        <span className="badge stale">清理候选 {c.gate_report.cleanup_candidates.length}</span>
                      </>
                    )}
                  </td>
                  <td>
                    {c.created_by}
                    <br />
                    <span className="muted">{c.created_at.replace('T', ' ').slice(0, 19)}</span>
                  </td>
                  <td>
                    <button className="btn small secondary" onClick={() => setExpanded(expanded === c.id ? null : c.id)}>
                      {expanded === c.id ? '收起' : '详情/清单'}
                    </button>
                  </td>
                </tr>
                {expanded === c.id && (
                  <tr key={`${c.id}-detail`}>
                    <td colSpan={7}>
                      <ComboDetail combo={c} onDownload={downloadManifest} />
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>

      {/* ============ 客户端安装状态 ============ */}
      <div className="panel">
        <h3>客户端安装（本地模拟：暂存→原子提交，断连保旧，撤回回退最后可用）</h3>
        <div className="client-grid">
          {state?.regions.map((rs) => {
            const activeCombo = rs.active?.combo_id ? comboById.get(rs.active.combo_id) : undefined
            return (
              <div key={rs.region_code} className="client-card">
                <div className="client-card-head">
                  <b className="mono">{rs.region_code}</b>
                  <span className="muted">{rs.region_name}</span>
                </div>
                {rs.active ? (
                  <div className="client-active">
                    <div>
                      活动记录 <b>#{rs.active.record_id}</b>
                      {activeCombo && <> ｜ 组合 <span className="mono">{activeCombo.combo_no}</span></>}
                    </div>
                    <div className="mono client-pkgs">{formatPkgNos(rs.active.package_nos)}</div>
                    <div className="prov-counts">
                      {Object.entries(rs.active.provenance_counts).map(([k, n]) => (
                        <span key={k} className="chip chip-sm">
                          <ProvenanceBadge provenance={k} /> ×{n}
                        </span>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="notice warn" style={{ margin: '6px 0' }}>
                    该地区尚无已安装组合
                  </div>
                )}

                {rs.staging.length > 0 && (
                  <div className="staging-box">
                    {rs.staging.map((s) => (
                      <div key={s.record_id} className="staging-item">
                        <span className="badge draft">暂存 {s.attempt_id}</span>
                        {s.fault && <span className="badge fallback">模拟断连</span>}
                        <button
                          className="btn small"
                          disabled={busy !== ''}
                          onClick={() => s.attempt_id && commitAttempt(s.attempt_id, rs.region_code)}
                        >
                          重试提交
                        </button>
                        <button
                          className="btn small ghost"
                          onClick={() => s.attempt_id && abortAttempt(s.attempt_id)}
                        >
                          放弃
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                <div className="toolbar" style={{ marginBottom: 0, marginTop: 8 }}>
                  <button
                    className="btn small"
                    disabled={busy === `install-${rs.region_code}` || selectedCombo === ''}
                    onClick={() => installCombo(rs.region_code)}
                  >
                    安装所选组合
                  </button>
                  <button
                    className="btn small secondary"
                    disabled={busy === `install-${rs.region_code}` || selectedCombo === ''}
                    onClick={() => installCombo(rs.region_code, 'disconnect_after_stage')}
                  >
                    模拟安装中断
                  </button>
                  <button
                    className="btn small danger"
                    disabled={!rs.active}
                    onClick={() => withdraw(rs.region_code)}
                  >
                    撤回当前包
                  </button>
                </div>
              </div>
            )
          })}
        </div>
        <div className="muted" style={{ marginTop: 10, fontSize: 12 }}>
          安装成功会记录实际包号与地区，并保存当时解析的完整有效集合快照；下方样例产品直接渲染该快照。
          安装中断时新组合只在暂存区，旧完整组合与活动指针不受影响；撤回当前包自动回指上一次成功安装。
        </div>
      </div>

      {/* ============ 包校验实验室 ============ */}
      <div className="panel">
        <h3>包校验实验室（客户端同时理解 flat-v1 与 overlay-v1）</h3>
        <div className="toolbar">
          <label>
            夹具场景
            <select value={labName} onChange={(e) => runLab(e.target.value)}>
              {fixtures.map((f) => (
                <option key={f.name} value={f.name}>
                  {f.name} — {f.title}
                </option>
              ))}
            </select>
          </label>
          <label>
            试安装到地区
            <select value={labRegion} onChange={(e) => setLabRegion(e.target.value)}>
              {regionCodes.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>
          <button className="btn small secondary" onClick={() => runLab(labName)}>
            重新校验
          </button>
          <button className="btn small" disabled={busy === 'fixture-install'} onClick={installFixture}>
            校验并安装此夹具
          </button>
        </div>

        {labFixture && <div className="notice info">{labFixture.title}；期望错误码：{labFixture.expected_codes.join('、') || '无（合法包）'}</div>}
        {labReport && (
          <div>
            <div className={labReport.ok ? 'notice ok' : 'notice err'}>
              校验结论：{labReport.ok ? '无致命错误，可安装' : `存在 ${labReport.errors.length} 个致命错误，安装必须拒绝`}
              {labReport.quarantined_entries.length > 0 && `；${labReport.quarantined_entries.length} 条覆盖被隔离退出有效集`}
            </div>
            {labReport.errors.length > 0 && (
              <table>
                <thead>
                  <tr>
                    <th>错误码</th>
                    <th>包</th>
                    <th>说明</th>
                  </tr>
                </thead>
                <tbody>
                  {labReport.errors.map((e, i) => (
                    <tr key={i}>
                      <td className="mono"><span className="badge fallback">{e.code}</span></td>
                      <td className="mono">{e.package ?? '—'}</td>
                      <td>{e.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {labReport.quarantined_entries.length > 0 && (
              <table style={{ marginTop: 10 }}>
                <thead>
                  <tr>
                    <th>隔离码</th>
                    <th>包/键</th>
                    <th>说明</th>
                  </tr>
                </thead>
                <tbody>
                  {labReport.quarantined_entries.map((q, i) => (
                    <tr key={i}>
                      <td className="mono"><span className="badge stale">{q.code}</span></td>
                      <td className="mono">
                        {q.package} / {q.key}
                      </td>
                      <td>{q.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <details>
              <summary className="muted" style={{ cursor: 'pointer', padding: '6px 0' }}>
                查看清单 JSON（{labFixture?.manifests.length ?? 0} 个包）
              </summary>
              <div className="code-block">{prettyJson(labFixture?.manifests ?? [])}</div>
            </details>
          </div>
        )}
      </div>

      {/* ============ 样例产品真实加载已安装组合 ============ */}
      <div className="panel">
        <h3>样例产品：打开即加载该地区「当前已安装组合」</h3>
        <div className="toolbar">
          <label>
            地区
            <select
              value={sampleRegion}
              onChange={(e) => setSampleRegion(e.target.value)}
            >
              {state?.regions.map((r) => (
                <option key={r.region_code} value={r.region_code}>
                  {r.region_code} · {r.region_name}
                </option>
              ))}
            </select>
          </label>
          <label style={{ flex: 1, minWidth: 280 }}>
            示例变量 JSON
            <textarea rows={3} value={varsText} onChange={(e) => setVarsText(e.target.value)} />
          </label>
          <button className="btn small" onClick={() => loadSample()}>
            加载样例
          </button>
        </div>

        {sample && (
          <>
            <div className="notice info">
              来源快照：记录 #{sample.install.record_id} ｜ 格式 {sample.install.format} ｜ 组合 {sample.install.combo_id ?? '外部夹具'} ｜
              包号 {formatPkgNos(sample.install.package_nos)}
            </div>
            {sample.errors.length > 0 && (
              <div className="notice err">
                {sample.errors.length} 个键渲染报错（缺变量等），已明确标出，不输出 undefined。
              </div>
            )}

            <h4 style={{ margin: '12px 0 8px' }}>10 个地区术语按钮（10 条特有覆盖）</h4>
            <div className="btn-grid region-glossary-grid">
              {sample.items
                .filter((i) => i.key.startsWith('rv.glossary.'))
                .map((i) => (
                  <button key={i.key} type="button" className="product-btn save" title={i.provenance}>
                    {i.error ? <span className="err-text">{i.error}</span> : i.text}
                    <span className="k">{i.key}</span>
                    <span style={{ display: 'block', marginTop: 2 }}>
                      <ProvenanceBadge provenance={i.provenance} />
                    </span>
                  </button>
                ))}
            </div>

            <h4 style={{ margin: '14px 0 8px' }}>模板 / 继承文案（含占位符与单复数）</h4>
            <div className="grid2">
              {sample.items
                .filter((i) => i.key.startsWith('rv.tpl.'))
                .map((i) => (
                  <div key={i.key} className="preview-box" style={{ marginBottom: 10 }}>
                    <div className="muted mono" style={{ fontSize: 12 }}>
                      {i.key} <ProvenanceBadge provenance={i.provenance} />
                    </div>
                    {i.error ? <div className="err-text">{i.error}</div> : <div className="rendered-text">{i.text}</div>}
                  </div>
                ))}
            </div>

            <details>
              <summary className="muted" style={{ cursor: 'pointer', padding: '6px 0' }}>
                全部 {sample.items.length} 键的逐键来源与文本
              </summary>
              <table>
                <thead>
                  <tr>
                    <th>键</th>
                    <th>渲染文本</th>
                    <th>来源</th>
                  </tr>
                </thead>
                <tbody>
                  {sample.items.map((i) => (
                    <tr key={i.key}>
                      <td className="mono">{i.key}</td>
                      <td>{i.error ? <span className="err-text">{i.error}</span> : i.text}</td>
                      <td>
                        <ProvenanceBadge provenance={i.provenance} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </>
        )}
      </div>
    </div>
  )
}

function ComboDetail({
  combo,
  onDownload,
}: {
  combo: RegionCombo
  onDownload: (packageId: number, packageNo: string) => void
}) {
  const acc = combo.accounting
  return (
    <div style={{ padding: '6px 4px' }}>
      <div className="account-grid">
        <div className="account-card">
          <div className="account-num">{acc.seed_scale.flat_total_text_entries}</div>
          <div className="account-lbl">平包展开文本总数（3 地区 × 100，自包含）</div>
        </div>
        <div className="account-card">
          <div className="account-num">{acc.seed_scale.overlay_payload_entries_total}</div>
          <div className="account-lbl">覆盖方式条目（基础 {acc.seed_scale.overlay_base_entries} + 地区 {acc.seed_scale.overlay_region_directive_entries}）</div>
        </div>
        <div className="account-card">
          <div className="account-num">{acc.dependency_refs}</div>
          <div className="account-lbl">requires 依赖引用（另计元数据；身份 pin {acc.identity_pins}）</div>
        </div>
        <div className="account-card warn-card">
          <div className="account-num">
            {acc.after_one_shared_base_text_change.overlay.base_package_redeliver_entries}
            <span className="account-sub">+{acc.after_one_shared_base_text_change.overlay.region_pair_rechecks} 配对复核</span>
          </div>
          <div className="account-lbl">改一条共同基础文本：覆盖重交基础 100，并对三地区重新核配对（非零工作）；平包则重交 {acc.after_one_shared_base_text_change.flat.text_entries_redelivered} 条</div>
        </div>
      </div>

      {combo.gate_report.issues.length > 0 && (
        <div className="notice err" style={{ marginTop: 10 }}>
          <b>内容门问题（组合不可安装）：</b>
          <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
            {combo.gate_report.issues.map((i, idx) => (
              <li key={idx} className="mono">
                [{i.code}] {i.region ? `${i.region}/` : ''}{i.key} — {i.message}
              </li>
            ))}
          </ul>
        </div>
      )}
      {combo.gate_report.cleanup_candidates.length > 0 && (
        <div className="notice warn" style={{ marginTop: 10 }}>
          <b>已删键地区覆盖（留待清理，已退出新包有效集）：</b>
          <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
            {combo.gate_report.cleanup_candidates.map((x, idx) => (
              <li key={idx} className="mono">
                {String(x.region)}/{String(x.key)}（override #{String(x.override_id)}）— {String(x.reason)}
              </li>
            ))}
          </ul>
        </div>
      )}
      {!combo.validation_report.ok && (
        <div className="notice err" style={{ marginTop: 10 }}>
          依赖校验错误：{combo.validation_report.errors.map((e) => `[${e.code}] ${e.message}`).join('；')}
        </div>
      )}

      <table style={{ marginTop: 10 }}>
        <thead>
          <tr>
            <th>包号</th>
            <th>格式/种类</th>
            <th>语言</th>
            <th>版本</th>
            <th>引用基础</th>
            <th>条目</th>
            <th>校验和</th>
            <th>清单</th>
          </tr>
        </thead>
        <tbody>
          {combo.packages.map((p) => (
            <tr key={p.id}>
              <td className="mono">{p.package_no}</td>
              <td>
                {p.format} / {p.kind}
              </td>
              <td>{p.language_code}</td>
              <td>{p.version}</td>
              <td className="mono" style={{ fontSize: 12 }}>
                {p.base_package_no ? `${p.base_package_no}@${p.base_version}` : '—'}
              </td>
              <td>{p.entry_count}</td>
              <td className="mono" style={{ fontSize: 11, maxWidth: 160, wordBreak: 'break-all' }}>
                {p.checksum.slice(0, 22)}…
              </td>
              <td>
                <button className="btn small ghost" onClick={() => onDownload(p.id, p.package_no)}>
                  下载 JSON
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
