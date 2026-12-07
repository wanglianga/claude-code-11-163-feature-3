# 产品本地化译审平台

同一个英文词在不同页面语境里含义可能不同（文件页 **Save = 保存文件**，促销页 **Save = 节省费用**）。
全局替换译文会让促销页冒出“保存”按钮。本平台把**消息键、原文、页面语境、示例数据、译稿、审核结论、发布批次**全部纳入流程：

- 产品人员录入消息键与原文模板（普通文本 / 具名占位符 / 单复数），原文改字不换键、删键保留历史引用；
- 译者按目标语言翻译，可用预填把同原文的已审译文带成**待审建议**（建议永不自动通过）；
- 另一位审核人在**页面样例 + 示例数据**中逐键确认后才能批准，译、审不能是同一账号；
- PM 按语言发布完整语言包，未审稿不得进包，缺译按固定规则回退当前原文并明确标识；
- 虚构文件页 / 促销页实际加载所选发布批次，切换语言、输入姓名与数量即可验证占位符与单复数；
- **地区语言变体管理（本次迭代）**：项目指定一个基础语言 + 多个地区变体（种子 `zh-CN` 基础 / `zh-TW`、`zh-HK`、`zh-SG`），
  每地区每键区分**未覆盖 / 明确地区译文 / 明确回原文**三态，空串须 PM 产品批准才算合法空白；
  解析按“地区明确状态 → 配对基础译文 → 回原文”进行，每处预览解释来源；地区审核决定不被基础更新覆盖；
- **发布组合 + 客户端安装**：实现者选定 **overlay-v1（基础包 + 地区覆盖包）** 生成器（种子规模 基础 100 + 三地区覆盖 30 = 130 条），
  协议内核与随附的**本地客户端模拟器同时可读 flat-v1 平包**（三地区各 100、共 300 条）；
  客户端校验缺基础包 / 错版本 / 依赖环 / 键身份错配，安装两阶段原子提交、断连保旧、撤回回退最后可用安装，
  样例产品从**实际安装快照**加载并显示包号与来源。协议规范见 [`docs/LANGUAGE_PACKAGE_PROTOCOL.md`](docs/LANGUAGE_PACKAGE_PROTOCOL.md)。

技术栈：**React 18 + TypeScript + Vite**（前端）、**FastAPI + SQLAlchemy + SQLite**（后端），不调用任何翻译服务。

---

## 一、目录结构

```
.
├── docs/
│   └── LANGUAGE_PACKAGE_PROTOCOL.md  地区包协议规范（flat-v1 / overlay-v1、校验码、原子安装语义）
├── backend/                FastAPI 后端
│   ├── app/
│   │   ├── main.py         路由入口（认证/键/译稿/预填/审核/发布/样例/审计，挂载地区与客户端路由）
│   │   ├── auth.py         演示会话与 X-Username 当前用户依赖
│   │   ├── i18n_template.py 模板解析、结构校验、占位符一致性、纯文本渲染
│   │   ├── models.py       模型（原有表 + 语言拓扑/地区状态/覆盖稿/地区审核/组合/包产物/客户端安装）
│   │   ├── schemas.py      请求/响应模式
│   │   ├── services.py     原有业务状态机与发布快照（原文改版钩子联动地区重核）
│   │   ├── region_data.py  地区演示数据集单一事实源（region 页 100 键 / 10 术语三地区译法）
│   │   ├── language_packages.py  包协议内核（纯标准库）：两种格式构造/解析/依赖环检测/键配对/解析
│   │   ├── region_services.py     地区拓扑与环规则、三态解析与来源解释、覆盖审核、组合生成与记账
│   │   ├── region_fixtures.py     六类协议演示夹具（合法 flat/overlay、缺包、错版本、环、身份错配）
│   │   ├── region_api.py   /api/regions/* 与 /api/client/* 路由
│   │   ├── client_service.py      Web 客户端安装状态机（暂存/原子提交/断连/撤回/已装快照渲染）
│   │   ├── seed.py         种子（44 核心键 + 地区 100 键/3 地区/30 覆盖/种子组合与初始安装，幂等）
│   │   └── ...
│   ├── client_sim/         本地客户端模拟器（独立文件态客户端，同时读两种格式）
│   │   ├── client.py       LocalClient：校验/暂存/原子提交/断连/撤回/show
│   │   ├── cli.py          `python -m client_sim.cli demo|install|commit|withdraw|show`
│   │   ├── make_fixtures.py 生成 fixtures/ 磁盘夹具
│   │   └── fixtures/       已生成的六类包目录（可直接安装）
│   ├── e2e_test.py         原有端到端验证（3 场景，独立临时库）
│   ├── region_e2e_test.py  地区变体端到端（3 场景 + CLI 模拟器子进程，独立临时库）
│   ├── Dockerfile / entrypoint.sh
│   └── requirements.txt
├── frontend/               React + TS 前端
│   ├── src/components/
│   │   ├── RegionPage.tsx    地区关系拓扑 + 逐键三态编辑/来源预览弹窗 + 审核队列
│   │   ├── ClientPage.tsx    发布组合详情/记账 + 客户端安装页 + 双格式校验实验室 + 已装样例
│   │   ├── regionUi.tsx      来源/状态徽标等共用组件
│   │   └── 登录、键编辑、译者、审核、发布、样例页、审计日志
│   ├── Dockerfile / nginx.conf
│   └── package.json
└── docker-compose.yml      一键启动（backend + frontend；后端镜像含 client_sim）
```

---

## 二、一键启动（Docker Compose）

```bash
docker compose up --build
```

- 前端（nginx 托管静态文件并反代 `/api`）：http://localhost:8080
- 后端 API：http://localhost:8000
- SQLite 数据持久化在命名卷 `i18n_data`（容器内 `/data/i18n_review.db`）；后端容器首次启动自动建表并写入种子数据（种子脚本幂等）。

停止：`docker compose down`（加 `-v` 同时删除数据卷）。

> 本交付环境未安装 docker 命令，Dockerfile/Compose 已按标准多阶段构建编写；以下“本地开发”方式已在容器内实际运行验证。

## 三、本地开发启动（已实际验证）

需要 Python 3.12 与 Node 22。

### 1. 后端（端口 8000）

```bash
cd backend
python3 -m venv ../.venv
../.venv/bin/pip install -r requirements.txt
../.venv/bin/python -m app.seed                 # 建表 + 种子数据（幂等）
../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 2. 前端（端口 5173，/api 自动代理到 8000）

```bash
cd frontend
npm install
npm run dev          # 开发模式
# 或 npm run build 后由静态服务器托管 dist/
```

打开 http://localhost:5173 ，用下方账号登录。

## 四、测试账号（演示环境，密码明文仅用于演示）

| 账号 | 密码 | 角色 | 能做什么 |
| --- | --- | --- | --- |
| `pm` | `pm123` | 产品经理 | 消息键录入/改版/删除、原有发布批次、**基础/地区关系维护、空串空白批准、生成地区发布组合** |
| `trans` | `trans123` | 译者 | 翻译、预填、保存草稿、提交审核、**地区逐键译文编辑与送审** |
| `rev` | `rev123` | 审核人 | 页面样例预览、批准 / 退回、**地区三态决定（明确回原文/恢复继承）、地区特译重核批准** |
| `dual` | `dual123` | 译者+审核人 | 验证“译者与审核人同一账号必须被阻断”（含地区覆盖稿） |

> 「语言包客户端」页对所有登录角色开放（模拟客户端安装/撤回/校验/样例加载）；
> 种子已为三个地区各预置一个 `COMBO-SEED-0001` 最后可用安装，登录后在该页与「地区变体管理」即可看到完整数据。

---

## 五、核心业务规则（均由程序强制）

### 模板（JSON 输入，见 `backend/app/i18n_template.py`）

- 普通消息是 JSON 字符串：`"Welcome back, {name}"`；
- 复数消息是**仅含** `countVar` / `one` / `other` 三字段的对象，`countVar` 是非负整数变量，数量恰为 1 选 `one`，其余（含 0）选 `other`，禁止嵌套分支；
- 花括号只表示具名占位符（变量名匹配 `[A-Za-z_][A-Za-z0-9_]*`），未闭合、孤立 `}`、空/非法变量名直接拒绝，不支持转义花括号；
- 译稿每个分支的占位符**名称与出现次数**必须与对应原文完全一致，少一个、多一个、重复一次都阻断；
- 渲染只替换已声明变量：缺变量明确报错，数量为负数/非整数报错，绝不输出 `undefined` 或静默吃字；渲染产物是纯文本，不把译稿当 HTML 执行（接口另给转义形式供页面安全展示）。

### 键与版本

- 键项目内唯一，重复录入返回 409；原文改字只新增版本号（`KeyRevision`），不换键；
- 改原文或迁移语境后，受影响的已审译稿自动重开审核（状态回到待审、标记 `stale`）；旧发布批次的快照文本不变；
- 删键是软删除，译稿、版本、审核流水、历史批次引用全部保留。

### 预填（实现一套可切换策略，两种都支持，二选一触发）

- `cross_context` 跨语境：同原文 + 同目标语言的已审译文即可跨页面带成待审建议，省录入但短词可能带错语境；
- `context_bound` 语境限定：还要求语境标签相同才给建议，错义少但跨页同译短句需手录；
- 建议只生成 `draft` 且打 `suggested` 标记，**永不直接算通过**，全部逐键人工审核，审核人必须看到当前页面与示例。

### 审核与发布

- 职责分离：译者不能审核、审核人不能翻译，最后译者与审核人同名时批准被拒；
- 只能审核“待审”状态且基于当前原文版本的译稿；
- 发布按语言冻结逐键快照（原文版本、语境、译文、审核人、是否回退），新旧原文不会混入同一批次；
- 缺译（未译/未批/源文变更后旧批准失效）固定回退**当前原文**，语言包用 `fallback_keys` 与条目 `is_fallback` 清楚标识。

---

## 六、地区语言变体管理（本次迭代交付）

### 6.1 数据规模（种子固定，程序内有断言）

- 语言拓扑：基础 **`zh-CN` 简体中文（中国大陆）**；地区 **`zh-TW` 繁體（台灣）**、**`zh-HK` 繁體（香港）**、**`zh-SG` 简体（新加坡）**，另有独立 `fr-FR`；
- 地区样例产品页 `region` 上恰好 **100 个键**：10 个地区术语（`rv.glossary.01..10`，三地区各有 curated 特有译法，如 Save：基础「保存」/ TW「儲存」/ HK「儲存」/ SG「储存」；Software：软件 / 軟體 / 軟件 / 软体）、80 个共享界面短语、10 个含占位符与单复数的模板键；
- 基础 zh-CN 的 100 条译文全部已批；**每个地区恰好 10 条明确覆盖（已批）、90 条未覆盖与基础相同**；
- 包记账（接口 `accounting` 与 `client_sim` 均核对）：
  - **平包 flat-v1**：每地区展开全部 100 条最终文本，3 地区共 **300 条**；单包可装、无依赖，但共享文字重复；
  - **覆盖包 overlay-v1（本项目所选生成协议）**：基础包 **100** 条 + 三地区覆盖 **30** 条差异决策 = **130** 条目，另计 3 条 `requires` 引用与每条 `key_id/source_revision/source_sha256` 配对元数据；
  - 改一条共同基础文本：平包需给三地区各重交 100 条（共 300）；覆盖方式重交基础 100 条，并对三个地区**重新原子配对/核版本/核键身份**（3 次真实复核，引用校验不是零工作）。

### 6.2 三态与解析（程序强制，前端每处给出来源解释）

- 每地区每键状态：`uncovered`（未覆盖）/ `override`（明确地区译文）/ `force_source`（明确回原文）；
- 解析顺序：**地区明确状态优先** → 未覆盖取**当前配对基础译文**（当前原文版本的已批稿）→ 基础缺译/过期按主任务规则**回当前原文**；
- 预览与样例每条返回 `provenance`：`region_override` / `region_force_source` / `base_inherited` / `source_fallback`，并附中文解释；
- **地区审核人把键设为「明确回原文」后，即使基础后来补译也继续显示原文**；点「恢复未覆盖」才恢复继承——两个操作在编辑器里都是真实按钮，接口 `PUT /api/regions/{region}/keys/{id}/decision`；
- **空字符串不是删除**：译者保存 `""` 时若该键未经 PM 批准空白，返回 422 `[BLANK_NOT_APPROVED]`；PM 在同一编辑器点「批准此空串为确实空白」（`blank-approval`）后才合法，预览显示空文本并带批准标记；
- 地区覆盖稿有独立状态机（draft→submitted→approved，退回回 draft）与审核流水，**译审同人阻断**同样适用（`dual` 验证）；
- 原文改版（PM PATCH 键）经 `services.update_key` 钩子联动：该键所有地区覆盖置 `needs_recheck=true`，已批的重开为 `submitted`，审核队列出现「待语义重核」；组合内容门把未重核/未批准项列为 blocking，`blocked` 组合禁止安装；
- 源键软删除后，其地区覆盖**保留在库中列入 `cleanup_candidates` 留待清理，并从新组合有效集合退出**；包条目携带 `key_id` 身份钉，同名新键（`key_id` 不同）在客户端配对时被隔离 `KEY_IDENTITY_MISMATCH`，绝不悄悄绑定。

### 6.3 包协议与客户端（实现者选 overlay 生成器，客户端双格式都懂）

- 规范文档：[`docs/LANGUAGE_PACKAGE_PROTOCOL.md`](docs/LANGUAGE_PACKAGE_PROTOCOL.md)（两种清单 schema、校验码表、原子安装状态机、HTTP 端点）；
- 服务端只生成 **overlay-v1**：`POST /api/regions/combos` 一次产出 1 个基础包 + 3 个地区覆盖包（固定种子组合号 `COMBO-SEED-0001`、固定包号 `LP-BASE-ZHCN-SEED1` / `LP-OV-ZHTW-SEED1` 等），清单含 sha256 校验和、精确 `package_no@version` 引用与键身份钉；
- 协议内核 `backend/app/language_packages.py` 同时实现 **flat-v1 构造/解析** 与 overlay 校验；随附**独立本地客户端模拟器** `backend/client_sim/`（自有文件状态，不依赖服务端），可安装两种格式并执行完整安装语义：

```bash
cd backend
../.venv/bin/python -m client_sim.make_fixtures   # 生成 fixtures/ 六类包
../.venv/bin/python -m client_sim.cli demo        # 8 场景一键演示（全新临时状态）
../.venv/bin/python -m client_sim.cli install --bundle fixtures/overlay_valid --region zh-TW
../.venv/bin/python -m client_sim.cli install --bundle fixtures/flat_valid   --region zh-TW
../.venv/bin/python -m client_sim.cli install --bundle fixtures/missing_base  --region zh-TW  # 拒绝
../.venv/bin/python -m client_sim.cli install --bundle fixtures/wrong_version --region zh-TW # 拒绝
../.venv/bin/python -m client_sim.cli install --bundle fixtures/cycle        --region zh-TW  # 拒绝
../.venv/bin/python -m client_sim.cli demo         # 含断连原子性与撤回回退
```

### 6.4 界面与六个规定演示场景的走法

前端新增两个导航页（登录后按角色可见）：

1. **地区变体管理**：
   - 「基础 / 地区关系」页展示 zh-CN→三地区星型拓扑，PM 可加地区（重复码 409、地区指向地区 422、改基础 409 均有提示）；
   - 「逐键覆盖与来源预览」页选地区、按键/状态过滤，表格直接显示每键当前渲染文本与来源徽标；点「编辑 / 解释」打开弹窗：左侧原文/基础/地区 JSON 编辑 + 示例渲染对照 + 空串 PM 批准；右侧两个状态决定按钮、覆盖稿送审/批准/退回、门控问题清单；
   - 「地区覆盖审核队列」汇总待审与待重核项，可直接打开同一处理弹窗。
2. **语言包客户端**：
   - 「发布组合」表显示每个组合的状态、各包条目数、内容门/依赖校验、300 vs 130 记账与改基础重交工作量；展开可看全部包清单、门控/清理明细并下载包 JSON；PM 可生成新组合；
   - 「客户端安装」卡片按地区显示**实际安装记录号、实际包号/版本、来源计数**，提供「安装所选组合」「模拟安装中断」「重试提交/放弃暂存」「撤回当前包」；
   - 「包校验实验室」内置六类夹具（合法 overlay、合法 flat、缺基础包、引用错版本、依赖环、同名键身份错配），一键运行校验并可把合法夹具直接安装到所选地区；
   - 「样例产品」用可调示例变量从**当前活动安装快照**渲染 region 页 100 键：10 个术语按钮带地区/基础/原文来源徽标，模板键展示占位符/单复数，底部有全量逐键表。

六个规定场景的对应验证位置：

| 要求场景 | 自动化覆盖 | 界面/CLI 演示 |
| --- | --- | --- |
| 缺基础包 | `region_e2e` combo_lifecycle（API 安装 409 `MISSING_DEPENDENCY`）、`client_sim demo` 场景 3 | 校验实验室选 `missing_base`；CLI install |
| 引用错版本 | `region_e2e` seed_accounting（校验端点 `VERSION_MISMATCH`）、CLI 场景 4 | 实验室 `wrong_version` |
| 依赖环 | `region_e2e` seed_accounting（`DEPENDENCY_CYCLE`）、CLI 场景 5 | 实验室 `cycle`；拓扑环规则在关系页 |
| 地区特译未重核 | `region_e2e` states_review（钩子 3 地区）+ combo_lifecycle（C2 blocked、安装 409、修复后 C3 ready） | 地区页待重核徽标/队列；客户端页组合门控明细 |
| 两个地区并行发布 | `region_e2e` combo_lifecycle（C1 装 zh-TW/zh-HK，zh-SG 保持种子；C3 同样两地区） | 客户端页两张地区卡片各自安装 |
| 撤回当前包 | `region_e2e` combo_lifecycle（断连→提交→撤回回种子记录）、CLI 场景 7/8 | 客户端页「撤回当前包」，回退最后可用安装 |
| 安装断连保旧/原子 | `region_e2e` combo_lifecycle（interrupted、活动指针不变、commit 切换）、CLI 场景 7 | 「模拟安装中断」+「重试提交」 |
| 删键覆盖退出/不绑同名键 | `region_e2e` combo_lifecycle（清理候选 + 清单无该键 + 状态保留）；CLI 场景 6（`KEY_IDENTITY_MISMATCH` 隔离） | 组合详情「清理候选」；实验室 `identity_mismatch` |

---

## 七、本题验证方式与实际验证结论

### 自动化端到端脚本（已实际执行通过）

```bash
cd backend
../.venv/bin/python e2e_test.py all          # 原有三个场景，各用独立临时 SQLite
../.venv/bin/python region_e2e_test.py all   # 地区变体三场景 + 客户端模拟器 CLI 子进程
../.venv/bin/python -m client_sim.cli demo   # 独立本地客户端双格式 8 场景
```

原有三场景实际运行输出（2026-12-07，本机 Python 3.12.10；种子扩展到 144 键后，
发布总量断言已同步为 144/140+4，场景内部计数不变）：

```
[OK] 场景 gov:     {"blocked": 14, "rejected": 0, "approved": 4, "reopened": 2}
[OK] 场景 cross:   {"suggestions": 38, "rejected": 10, "rework_new": 10, "approved": 38}
[OK] 场景 context: {"suggestions": 18, "new_entries": 20, "reset_reused": 10, "approved": 38}
E2E_ALL_PASSED
```

地区变体端到端实际运行输出（2026-12-07，全部断言通过）：

```
[OK] 地区场景 seed_accounting: {"topology": 4, "topology_rules": 4,
     "keys_zh-TW": 100, "keys_zh-HK": 100, "keys_zh-SG": 100,
     "accounting": {"flat": 300, "overlay": 130}, "seed_install_sample": 100, "fixtures": 6}
[OK] 地区场景 states_review:   {"force_source": 2, "blank": 1, "review_gate": 1, "recheck_hook": 3}
[OK] 地区场景 combo_lifecycle: {"installs": 2, "disconnect": 1, "withdraw": 1,
     "blocked": 1, "cleanup": 1, "repress": 2}
[OK] 本地客户端模拟器双格式 demo: {"client_sim_demo": "passed"}
REGION_E2E_ALL_PASSED
```

`client_sim.cli demo` 的 8 个场景逐条 `[OK]`，结尾 `CLIENT_SIM_DEMO_PASSED`，覆盖：
300/130 记账与改基础文本工作量；flat 100 条单包安装；overlay 三地区并行；
`MISSING_DEPENDENCY` / `VERSION_MISMATCH` / `DEPENDENCY_CYCLE` 拒绝；
`KEY_IDENTITY_MISMATCH` 隔离后同名键保持基础文本；断连后旧组合 `attempt` 不变、
暂存完整、重试提交原子切换；撤回回指上一次可用安装且 zh-SG 特译仍为「储存」。

地区脚本三个场景分别用独立临时 `APP_DATA_DIR`，通过 FastAPI TestClient 走真实 HTTP 栈与
真实种子/服务层，关键断言包括：三地区 90/10/0 计数、三态优先级与抗基础补译、
空串 BLANK_NOT_APPROVED 阻断与 PM 批准后合法、dual 自审阻断、原文改版三地区待重核、
blocked 组合安装 409 且旧种子安装样例仍返回旧文本、断连/提交/撤回记录号链、
平包经安装端点装入并被样例快照加载、删键覆盖进入清理候选且不出现在新清单。

### 前端与 HTTP 链路（已实际执行）

- `npm run build`：TypeScript 严格模式（`tsc -b`，含 noUnusedLocals）+ Vite 构建通过，
  43 模块，产物 `dist/assets/index-*.js 212.89 kB`、CSS `10.65 kB`；
- 用默认数据目录实启 `uvicorn app.main:app --host 127.0.0.1 --port 8000` 并跑真实 HTTP 冒烟：
  登录 pm → 拓扑 → zh-HK `rv.glossary.02=軟件`（region_override）→ 种子组合 130 条目 →
  三地区种子安装包号 `LP-OV-ZH{H,K,S}G-SEED1` → zh-HK 样例 100 键 0 错误 →
  新组合 ready → zh-TW 断连安装返回 interrupted 且活动记录仍为 #1 → commit 切到记录 #4（新包号）→
  withdraw 回退记录 #1（`LP-OV-ZHTW-SEED1`）→ 缺基础包安装 409 `MISSING_DEPENDENCY`，全部符合预期；
- 实启 `vite dev`（5173）：首页 SPA 正常返回，`/api/health` 与 `/api/regions/topology`
  经代理转发到 8000（无认证 401、带 `X-Username: pm` 200）。
- 本交付环境未安装 docker 命令，未实际构建镜像；`Dockerfile`/`docker-compose.yml` 已按标准
  多阶段构建更新（后端镜像额外 `COPY client_sim`），有 Docker 环境时 `docker compose up --build` 可一键启动。

三个场景覆盖：

1. **gov 治理规则（14 次程序阻断 + 2 次重开审核）**
   - 同名键冲突 409；未闭合/孤立/非法花括号、复数缺分支、嵌套对象录入即阻断；
   - 译稿占位符少一个、多一个、次数不一致、复数类型不匹配、分支缺 `{count}` 全部阻断；
   - `dual` 自译自审被“职责分离冲突”阻断；译者审核、审核人翻译返回 403；
   - 原文改版后旧批准重开且不能直接批准；复数源分支变化后旧批准不进发布包、按新原文回退；
   - 发布后再改原文：旧批次快照冻结可看当时文本，新批次只含新原文；
   - 单复数选择（1→one，0/5→other）、负数/字符串 count 报错、缺变量报错、无 `undefined`、HTML 不执行；
   - 软删除后历史批次引用保留；第二语言不复用译文、整包回退。
2. **cross 跨语境预填**：精确预填 **38** 条建议（4 个演示键无同原文来源）；促销 10 个 Save 被带成“保存”，审核人对照促销语境**退回 10 条**，译者改译“节省”后重新送审；其余 28 条逐键批准；最终 40 个核心键全部进包，样例页促销 Save 显示“节省”、Reset 显示“重置”，文件页 Save 显示“保存”；同原文不同键的审核结论分别保留。
3. **context 语境限定预填**：只预填文件页 **18** 条；促销 **20** 键全部为空须新录，其中 10 个 Reset 人工复用“重置”、10 个 Save 新译“节省”，逐键审核后同样交付 40 个核心译文。

### 原有链路在扩展种子后的补充核对

- 原有 `npm run build` 与 `uvicorn` + `vite dev` 链路在加入地区页面后仍通过（最新构建 43 模块，见上）；
- 全新种子下用原「发布管理」对 `zh-CN` 生成批次：总量 144（原 44 键 + region 页 100 键），
  已批 102（原 2 条核心 + 地区基础 100 条）、缺译回退 42（原 38 个未批核心 + 4 个模板演示键），
  缺译清单与 `fallback_keys` 标识逻辑不变；基线 e2e 的总量断言已同步为 144 / 140+4（流程内批准后的口径）；
- 原虚构产品页面空变量调用仍返回明确错误（`缺少数量变量 'count'`、`缺少示例变量：['name']`），全部输出无 `undefined`。

### 手工界面验证建议（原有流程）

1. `pm` 登录 → 产品键编辑：尝试新建重复键看 409；把 `file.item_count` 原文改字，观察版本号与译稿重开；
2. `trans` 登录 → 译者工作区：分别点两种预填，对比建议数 38 / 18；故意把译稿占位符删掉一个保存，看程序阻断；
3. `rev` 登录 → 审核页面预览：对促销页 Save 的“保存”建议点退回；在预览弹窗改 `count` 为 0/1/5 看单复数；
4. 换 `dual` 自译自审，看职责分离阻断；
5. `pm` → 发布管理生成批次，查看缺译清单、回退标识并下载语言包 JSON；
6. 虚构产品页面：切换批次/页面，输入姓名、金额、数量，观察占位符替换与单复数，清空数量看报错。

### 手工界面验证建议（地区变体六场景）

1. `pm` → **地区变体管理 → 基础/地区关系**：看到 zh-CN 与三地区星型拓扑；试加重复 `zh-TW` 看 409；
2. `rev` → **逐键覆盖**选 zh-TW，打开 `rv.demo` 类键或任一 `rv.action.02`：点「设为明确回原文」，
   再由 `trans` 给该键基础语言补译并由 `rev` 批准，回到地区行确认仍显示原文；点「恢复未覆盖」后变为继承基础；
3. `trans` 在弹窗把某键译文改成空串保存 → 看到 `BLANK_NOT_APPROVED` 阻断；`pm` 点「PM 批准此空串」后再保存成功；
4. `rev` → **地区覆盖审核队列**：用 `dual` 保存并送审后自审，看到职责分离 409；换 `rev` 批准；
5. `pm` 把 `rv.glossary.01` 原文改为 `Save now` → 地区页三地区该键出现「待语义重核」；
   `pm` → **语言包客户端**生成组合，看到组合 `blocked` 与三条 `REGION_OVERRIDE_NEEDS_RECHECK`，对 zh-TW 安装被 409 拒绝、样例仍是旧文本；
6. 按 6.4 修复三地区特译并重发组合 → `ready`；在客户端页分别对 zh-TW / zh-HK 点「安装所选组合」（两地区并行），
   对 zh-TW 再点「模拟安装中断」→ 看到旧记录仍生效，点「重试提交」→ 点「撤回当前包」→ 回退到种子记录；
7. 校验实验室依次选 `missing_base` / `wrong_version` / `cycle` / `identity_mismatch` 查看错误码与隔离条目；
   选 `flat_valid` 点「校验并安装此夹具」到 zh-TW，下方样例产品确认按平包快照加载；
8. 命令行另跑 `cd backend && ../.venv/bin/python -m client_sim.cli demo`，观察 8 场景 `CLIENT_SIM_DEMO_PASSED`。

---

## 八、数据模型摘要

| 表 | 作用 |
| --- | --- |
| `users` / `pages` | 账号（含双职账号）、虚构页面与语境标签（含地区样例页 `region`） |
| `message_keys` | 键（唯一）、所属页面、当前语境、示例数据、当前版本、软删除标记 |
| `key_revisions` | 每次原文/语境变化的版本快照，译稿与批次引用具体版本 |
| `translations` | 键×语言（含基础 zh-CN 与 fr-FR）译稿、状态机、基线版本、建议标记、译者/审核人 |
| `review_records` | 基础译稿批准/退回流水，可追到原文版本 |
| `prefill_suggestions` | 预填建议来源、策略与落地情况 |
| `release_batches` / `release_items` | 原有按语言发布批次与逐键冻结快照（含回退标识、审核人） |
| `language_variants` | 项目语言拓扑：唯一 `base` + 多个 `region`（`parent_code` 单指基础）+ 独立 `plain` |
| `region_key_states` | 地区×键三态决策（uncovered/override/force_source）与空串产品批准留痕 |
| `region_overrides` | 地区明确译文工作稿与审核状态机、`source_revision`、`needs_recheck`、译者/审核人 |
| `region_review_records` | 地区覆盖稿批准/退回流水 |
| `region_combos` | 发布组合（overlay-v1）：状态 ready/blocked、内容门报告、依赖校验报告、记账 |
| `package_artifacts` | 组合内每个语言包完整清单 JSON、包号/版本/引用基础包、条目数、sha256 校验和 |
| `client_install_records` | 客户端安装/暂存/撤回流水：实际包号、版本、attempt、有效集合快照 |
| `client_active_installs` | 每客户端×地区当前活动安装记录指针（原子切换；撤回回指上一次成功安装） |
| `event_logs` | 全平台操作审计日志（含 `region.*`、`client.*` 动作） |
