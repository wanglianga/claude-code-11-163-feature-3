# 地区语言包交付协议规范（flat-v1 / overlay-v1）

本文件是地区语言变体功能的**交付协议规范**。平台实现者选择 **overlay-v1（基础包 + 地区覆盖包）**
作为服务端唯一生成器（`backend/app/region_services.py::build_combo`）；
本地客户端模拟器（`backend/client_sim/`）与协议内核（`backend/app/language_packages.py`）
**同时理解 flat-v1 与 overlay-v1 两种格式**，并对两种格式提供同一套校验/解析/原子安装语义。

- 协议内核只依赖 Python 标准库，服务端与客户端共用同一份构造、校验、环检测与解析实现；
- 模拟器是独立文件态客户端：`python -m client_sim.cli demo` 可一键演示全部规定场景；
- 本规范中的规模数字与 `backend/app/region_data.py` 的种子数据集（region 页 100 键）一致。

---

## 1. 领域与解析优先级

项目有且仅有一个**基础语言**（种子为 `zh-CN`）和多个**地区变体**（种子为 `zh-TW` / `zh-HK` / `zh-SG`）。
每个地区在拓扑上只有一个父节点，且父节点必须是基础语言（星型依赖）；服务端对父链做环检测，
包依赖图的环由客户端校验器检测。

每个「地区 × 键」有三种互斥明确状态（`region_key_states.mode`）：

| 状态 | 含义 | 解析结果 |
| --- | --- | --- |
| `uncovered` 未覆盖 | 地区未作明确决定 | 取**当前配对基础译文**（基础语言该键当前原文版本的已批稿）；基础缺译/未批/过期时，按主任务规则回退**当前原文** |
| `override` 明确地区译文 | 地区维护自己的译法 | 取地区覆盖稿文本（须通过模板占位符校验与审核门）；空字符串只有经 PM 产品批准（`blank_approved`）才合法，空串**不是删除** |
| `force_source` 明确回原文 | 地区审核人要求显示原文 | 直接取当前原文模板；**即使基础后来补译也继续显示原文**，只有改回 `uncovered` 才恢复继承 |

解析顺序（`region_services.resolve_region_key`）：

```
地区明确状态?
├─ force_source        -> 原文（provenance=region_force_source）
├─ override（有稿）     -> 地区译文（provenance=region_override；空白需产品批准）
└─ uncovered / 无稿
   ├─ 基础当前版本已批译文 -> 基础译文（provenance=base_inherited）
   └─ 基础缺译            -> 当前原文（provenance=source_fallback）
```

每处预览/样例条目都返回 `provenance` 与中文 `label`，界面必须解释文本究竟来自
**地区 / 基础 / 原文**。地区状态与覆盖稿独立于基础译稿：基础更新、基础补译、基础重审
都不会改写地区的三态决定；原文改版只会给地区覆盖稿打 `needs_recheck` 并重开审核，
不会自动改其文本或状态。

## 2. 两种包格式

### 2.1 flat-v1（平包 / 自包含）

每个地区一个包，`entries` 展开该地区**全部 100 个最终文本**，每条带 `provenance`。

```json
{
  "format": "flat-v1",
  "kind": "flat-region",
  "package_no": "LP-FLAT-ZHTW-20261207-AB12CD34",
  "combo_no": "COMBO-20261207-120000-abcdef",
  "version": "1.0.0",
  "language": "zh-TW",
  "language_name": "繁體中文（台灣）",
  "entry_count": 100,
  "entries": [
    {
      "key": "rv.glossary.01",
      "key_id": 101,
      "source_revision": 1,
      "source_sha256": "<原文规范模板的 sha256>",
      "template": "儲存",
      "provenance": "region_override"
    }
  ],
  "checksum": "sha256:<对除 checksum 外字段规范化 JSON 的 sha256>"
}
```

特点：单包即可安装、无运行时依赖；共享文字（90 条与基础相同）在每个地区重复传输。
改一条共同基础文本后，需要给三个地区各重交 100 条，共 **300 条**文本。

### 2.2 overlay-v1（基础包 + 地区覆盖包，本任务所选生成协议）

**基础包**（`kind="base"`）含基础语言全部 100 条最终文本（基础缺译项按主规则回退原文并标 `is_fallback`）：

```json
{
  "format": "overlay-v1",
  "kind": "base",
  "package_no": "LP-BASE-ZHCN-SEED1",
  "combo_no": "COMBO-SEED-0001",
  "version": "1.0.0",
  "language": "zh-CN",
  "language_name": "简体中文（中国大陆·基础语言）",
  "entry_count": 100,
  "entries": [ {"key": "...", "key_id": 1, "source_revision": 1, "source_sha256": "...",
                "template": "保存", "is_fallback": false} ],
  "checksum": "sha256:..."
}
```

**地区覆盖包**（`kind="region-overlay"`）只含差异决策（种子每地区 10 条），
并通过 `requires` **精确引用**配对基础包的 `package_no + version + format + kind`：

```json
{
  "format": "overlay-v1",
  "kind": "region-overlay",
  "package_no": "LP-OV-ZHTW-SEED1",
  "combo_no": "COMBO-SEED-0001",
  "version": "1.0.0",
  "language": "zh-TW",
  "language_name": "繁體中文（台灣）",
  "base_language": "zh-CN",
  "requires": [
    {"package_no": "LP-BASE-ZHCN-SEED1", "version": "1.0.0",
     "format": "overlay-v1", "kind": "base"}
  ],
  "entry_count": 10,
  "entries": [
    {
      "key": "rv.glossary.01", "key_id": 101, "source_revision": 1, "source_sha256": "...",
      "decision": "override",
      "template": "儲存",
      "provenance": "region_override",
      "review_status": "approved",
      "needs_recheck": false,
      "blank_approved": false
    },
    {
      "key": "rv.some.force",
      "decision": "force_source",
      "template": "<当前原文模板快照>",
      "provenance": "region_force_source"
    }
  ],
  "checksum": "sha256:..."
}
```

`decision` 取值：

- `override`：明确地区译文；`template` 是地区模板（空串须 `blank_approved=true`）；
- `force_source`：明确回原文；`template` 携带当时原文快照，使覆盖包自身也可解释。

规模（题目固定）：基础 **100** + 三地区覆盖 **3×10=30** = **130** 个条目；
另有 3 条 `requires` 依赖引用、每条目 `key_id/source_revision/source_sha256` 身份配对元数据（另计）。
改一条共同基础文本后：重交基础包 **100** 条；三个地区覆盖包差异文本不必重写，
但必须用新基础包号/版本**重新原子配对**，并逐地区复核依赖存在、版本精确一致、
键身份与原文指纹——引用校验是真实工作（3 次配对复核），不是零成本。

## 3. 客户端校验规则（`language_packages.validate_bundle`）

安装一组包前必须全部通过；返回结构化报告 `{ok, errors[], quarantined_entries[], packages[], dependency_graph}`。

致命错误 `errors[].code`（任一存在即拒绝整组安装）：

| code | 含义 | 规定演示场景 |
| --- | --- | --- |
| `UNKNOWN_FORMAT` / `MISSING_FIELD` / `ENTRY_COUNT_MISMATCH` / `NOT_OBJECT` | 清单结构非法 | — |
| `CHECKSUM_MISSING` / `CHECKSUM_MISMATCH` | 校验和缺失/不一致（传输不完整或被改） | — |
| `DUPLICATE_PACKAGE` | 同一包号在组合中重复 | — |
| `MISSING_DEPENDENCY` | 覆盖包 `requires` 的基础包不在组合中（**缺基础包**） | `missing_base` 夹具 |
| `VERSION_MISMATCH` | 引用包号相同但版本不精确相等（**引用错版本**，如要求 9.9.9 实际 2.0.0） | `wrong_version` 夹具 |
| `FORMAT_INCOMPATIBLE` / `DEPENDENCY_KIND_MISMATCH` | 依赖格式/种类不符 | — |
| `DEPENDENCY_CYCLE` | `requires` 图存在有向环（**依赖环**，报告含环路径） | `cycle` 夹具 |

条目级隔离 `quarantined_entries[]`（不阻断其余完整组合，但该覆盖条目不进入有效集合）：

| code | 含义 |
| --- | --- |
| `KEY_NOT_IN_BASE` | 覆盖键在基础包中不存在 |
| `KEY_IDENTITY_MISMATCH` | 同名键但 `key_id` 不一致：源键删除后出现同名新键时，旧地区覆盖**不得悄悄绑定**到新键，留待清理 |
| `SOURCE_PIN_MISMATCH` | 覆盖与基础的原文版本/指纹不配对，需重新核配对 |

平台发布组合另有**内容门**（`RegionCombo.gate_report`）：地区覆盖稿未批准、
`source_revision` 落后或 `needs_recheck=true`（地区特译在基础改原文后未重核语义）、
空串未获产品批准，都会把组合置为 `blocked`；`blocked` 组合的包产物仍快照落库，
但安装接口返回 409 并拒绝。修复流程：译者按新原文重存 → 送审 → 审核人批准（清除重核标记）
→ PM 重新生成组合（`ready`）→ 安装。

## 4. 原子安装与断连语义

Web 客户端模拟（`app/client_service.py`，状态落库 + `APP_DATA_DIR/client_state/`）
与文件客户端（`backend/client_sim/client.py`，状态目录）遵循同一状态机：

1. **校验+解析**：`validate_bundle` 通过后 `resolve_bundle` 把基础铺底、覆盖逐条应用，
   得到每地区 `{key: {template, provenance, ...}}` 完整有效集合；
2. **暂存**：整组包与 `effective.json` 写入 `staging/<attempt_id>/`，安装流水置 `staging`；
   此时活动指针、旧安装目录、数据库 `ClientActiveInstall` 一律不动；
3. **模拟断开**：请求带 `fault=disconnect_after_stage` 时停在暂存并返回 `interrupted`；
   旧完整组合继续服务（样例产品仍读旧安装快照）。可 `commit`（重试完成）或 `abort`（清理暂存）；
4. **提交**：快照复制到 `installed/<region>/<record_id>/`，写 `current.json` 指针，
   用「临时文件 + `os.replace`」原子换指针，并在同一数据库事务切换活动记录；
   安装成功流水记录**实际包号与地区**（`package_nos` / `versions`）；
5. **撤回**：`withdraw <region>` 追加撤回流水，活动指针回指**上一次成功安装**
   （最后一次可用安装）；种子数据为三地区各预置了 `COMBO-SEED-0001` 的安装记录，
   因此演示「安装新版 → 撤回当前包」后必然回退到可解释的完整种子组合。

样例产品加载的是**当前活动安装记录里的有效集合快照**（`/api/client/sample/{page}`），
不是后台实时拼接，也不是只改一个“已部署”标记——安装记录、包号、快照与渲染结果一致。

## 5. 本地客户端模拟器使用

```bash
cd backend
../.venv/bin/python -m client_sim.make_fixtures     # 生成 client_sim/fixtures/ 六类夹具
../.venv/bin/python -m client_sim.cli demo          # 一键 8 场景演示（全新临时状态）
# 或手动：
../.venv/bin/python -m client_sim.cli install --bundle fixtures/overlay_valid --region zh-TW
../.venv/bin/python -m client_sim.cli install --bundle fixtures/flat_valid --region zh-TW
../.venv/bin/python -m client_sim.cli install --bundle fixtures/missing_base --region zh-TW  # 拒绝
../.venv/bin/python -m client_sim.cli install --bundle fixtures/wrong_version --region zh-TW  # 拒绝
../.venv/bin/python -m client_sim.cli install --bundle fixtures/cycle --region zh-TW          # 拒绝
../.venv/bin/python -m client_sim.cli show --region zh-TW --keys rv.glossary.01,rv.action.01
../.venv/bin/python -m client_sim.cli withdraw --region zh-SG
../.venv/bin/python -m client_sim.cli state
```

`demo` 覆盖：300/130 记账与改基础文本工作量；flat 单包安装；overlay 两地区并行；
缺基础包；错版本；依赖环；同名新键身份隔离；断连暂存原子性与重试提交；撤回回退最后可用。
实际运行结论见 README「验证方式」一节。

## 6. HTTP 端点速览

| 方法/路径 | 作用 |
| --- | --- |
| `GET /api/regions/topology` | 基础/地区拓扑 |
| `POST /api/regions/base` / `POST /api/regions/variants` / `PUT /api/regions/variants/{code}/parent` | PM 维护关系（环/单父规则） |
| `GET /api/regions/{region}/keys?page_code=region` | 100 键逐键状态 + 来源解释 + 预览 + 门控 |
| `PUT /api/regions/{region}/keys/{id}/decision` | 三态切换（`uncovered` / `force_source`） |
| `PUT /api/regions/{region}/keys/{id}/override` | 译者保存地区译文（空串需先批准） |
| `POST /api/regions/{region}/keys/{id}/blank-approval` | PM 空串产品批准 |
| `GET /api/regions/review-queue/list` | 待审/待重核队列 |
| `POST /api/regions/overrides/{id}/submit` / `review?approve=` | 地区覆盖稿送审/审核（职责分离） |
| `POST /api/regions/combos` / `GET /api/regions/combos/list` / `GET /api/regions/combos/{id}` | 生成/查看发布组合（含门控、校验、记账） |
| `GET /api/regions/packages/{id}/manifest` | 下载完整包清单 |
| `GET /api/client/state` | 每地区活动安装、暂存、历史 |
| `POST /api/client/install` | 按 `combo_id` 或直接给 `manifests` 安装（支持 `fault`） |
| `POST /api/client/attempts/{aid}/commit|abort` | 暂存重试/放弃 |
| `POST /api/client/withdraw` | 撤回当前包回退最后可用 |
| `POST /api/client/validate-bundle` / `GET /api/client/fixtures` | 双格式校验实验室与六类夹具 |
| `GET /api/client/sample/region?region_code=&variables=` | 从已安装快照真实渲染样例产品 |
